// SPDX-License-Identifier: GPL-2.0
/*
 * Safe, read-only implementation of the OpenZynqSDR /dev/sdrdma read ABI.
 * The PL owns the reserved DDR windows. This driver only maps the declared
 * reserved-memory region, reads its ping-pong buffers, and services the three
 * platform IRQs. It does not start RX, program clocks, or write PL registers.
 */
#include <linux/atomic.h>
#include <linux/compat.h>
#include <linux/fs.h>
#include <linux/ioctl.h>
#include <linux/interrupt.h>
#include <linux/io.h>
#include <linux/kernel.h>
#include <linux/miscdevice.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/of_address.h>
#include <linux/platform_device.h>
#include <linux/slab.h>
#include <linux/uaccess.h>

#define SDRDMA_COMPATIBLE       "openzynqsdr"
#define SDRDMA_RESERVED_PATH    "/reserved-memory/buffer@0x1f400000"
#define SDRDMA_EXPECTED_BASE    0x1f400000ULL
#define SDRDMA_SOUND_OFFSET     0x00000
#define SDRDMA_WF0_OFFSET       0x10000
#define SDRDMA_WF1_OFFSET       0x20000
#define SDRDMA_RING_SLOTS       3
#define SDRDMA_SOUND_WORDS      (8 * 2 * 200)
#define SDRDMA_SOUND_BYTES      (SDRDMA_SOUND_WORDS * sizeof(u32))
#define SDRDMA_WF_WORDS         8192
#define SDRDMA_WF_BYTES         (SDRDMA_WF_WORDS * sizeof(u32))
#define SDRDMA_SOUND_WINDOW     (sizeof(u32) + 2 * SDRDMA_SOUND_BYTES)
#define SDRDMA_WF_WINDOW        (2 * sizeof(u32) + SDRDMA_WF_BYTES)

#define RX_READ_BAD_SIZE       10
#define RX_READ_NO_DATA        11
#define RX_READ_OK             20

struct rx_read_op {
	__u32 destination;
	__u32 length;
	__u32 result;
} __packed;
#define RX_READ _IOWR('Z', 6, struct rx_read_op)

struct wf_read_op {
	__u16 channel;
	__u32 destination;
	__u32 length;
	__u32 result;
} __packed;
#define WF_READ _IOWR('Z', 12, struct wf_read_op)
#define RX_START _IOW('Z', 4, __u32)

struct sound_frame {
	u32 status_before;
	u32 status_after;
	u64 irq_sequence;
	u8 samples[SDRDMA_SOUND_BYTES];
};

struct sound_queue {
	struct mutex lock;
	struct sound_frame *frames;
	unsigned int head;
	unsigned int tail;
	unsigned int count;
	u64 irq_count;
	u64 captured;
	u64 dropped;
	u64 unstable;
};

struct wf_buffer {
	struct mutex lock;
	u8 *samples;
	bool ready;
	u64 irq_count;
	u64 captured;
	u64 dropped;
};

struct sdrdma_device {
	struct device *dev;
	void __iomem *window;
	resource_size_t window_size;
	struct sound_queue sound;
	struct wf_buffer wf[2];
	struct miscdevice misc;
	int irq[3];
	struct mutex lifecycle_lock;
	atomic_t opened;
	bool going_away;
};

static irqreturn_t sdrdma_sound_irq_thread(int irq, void *data)
{
	struct sdrdma_device *s = data;
	struct sound_queue *q = &s->sound;
	void __iomem *base = s->window + SDRDMA_SOUND_OFFSET;
	struct sound_frame *frame;
	u32 state_before, state_after;

	state_before = ioread32(base);
	if (state_before > 1) {
		mutex_lock(&q->lock);
		q->irq_count++;
		q->dropped++;
		mutex_unlock(&q->lock);
		return IRQ_HANDLED;
	}

	mutex_lock(&q->lock);
	q->irq_count++;
	if (q->count == SDRDMA_RING_SLOTS) {
		q->dropped++;
		mutex_unlock(&q->lock);
		return IRQ_HANDLED;
	}
	frame = &q->frames[q->head];
	frame->status_before = state_before;
	memcpy_fromio(frame->samples, base + sizeof(u32) +
		      state_before * SDRDMA_SOUND_BYTES, SDRDMA_SOUND_BYTES);
	state_after = ioread32(base);
	frame->status_after = state_after;
	frame->irq_sequence = q->irq_count;
	if (state_before != state_after)
		q->unstable++;
	q->head = (q->head + 1) % SDRDMA_RING_SLOTS;
	q->count++;
	q->captured++;
	mutex_unlock(&q->lock);
	return IRQ_HANDLED;
}

static irqreturn_t sdrdma_wf_irq_thread(int irq, void *data)
{
	struct sdrdma_device *s = data;
	int channel = irq == s->irq[1] ? 0 : 1;
	struct wf_buffer *wf = &s->wf[channel];
	resource_size_t offset = channel ? SDRDMA_WF1_OFFSET : SDRDMA_WF0_OFFSET;

	mutex_lock(&wf->lock);
	wf->irq_count++;
	if (wf->ready) {
		wf->dropped++;
		mutex_unlock(&wf->lock);
		return IRQ_HANDLED;
	}
	memcpy_fromio(wf->samples, s->window + offset + 2 * sizeof(u32), SDRDMA_WF_BYTES);
	wf->ready = true;
	wf->captured++;
	mutex_unlock(&wf->lock);
	return IRQ_HANDLED;
}

static int sdrdma_open(struct inode *inode, struct file *file)
{
	struct miscdevice *misc = file->private_data;
	struct sdrdma_device *s = container_of(misc, struct sdrdma_device, misc);

	mutex_lock(&s->lifecycle_lock);
	if (s->going_away) {
		mutex_unlock(&s->lifecycle_lock);
		return -ENODEV;
	}
	atomic_inc(&s->opened);
	mutex_unlock(&s->lifecycle_lock);
	file->private_data = s;
	return 0;
}

static int sdrdma_release(struct inode *inode, struct file *file)
{
	struct sdrdma_device *s = file->private_data;

	atomic_dec(&s->opened);
	return 0;
}

static long sdrdma_rx_read(struct sdrdma_device *s, void __user *arg)
{
	struct rx_read_op op;
	u8 *copy = NULL;
	u32 result = RX_READ_NO_DATA;

	if (copy_from_user(&op, arg, sizeof(op)))
		return -EFAULT;
	if (op.length != SDRDMA_SOUND_BYTES) {
		result = RX_READ_BAD_SIZE;
	} else if (op.destination) {
		copy = kmalloc(SDRDMA_SOUND_BYTES, GFP_KERNEL);
		if (!copy)
			return -ENOMEM;
		mutex_lock(&s->sound.lock);
		if (s->sound.count) {
			memcpy(copy, s->sound.frames[s->sound.tail].samples, SDRDMA_SOUND_BYTES);
			s->sound.tail = (s->sound.tail + 1) % SDRDMA_RING_SLOTS;
			s->sound.count--;
			result = RX_READ_OK;
		}
		mutex_unlock(&s->sound.lock);
		if (result == RX_READ_OK && copy_to_user((void __user *)(unsigned long)op.destination,
							 copy, SDRDMA_SOUND_BYTES)) {
			kfree(copy);
			return -EFAULT;
		}
		kfree(copy);
	} else {
		result = RX_READ_BAD_SIZE;
	}
	op.result = result;
	return copy_to_user(arg, &op, sizeof(op)) ? -EFAULT : 0;
}

static long sdrdma_wf_read(struct sdrdma_device *s, void __user *arg)
{
	struct wf_read_op op;
	struct wf_buffer *wf;
	u8 *copy = NULL;
	u16 channel;
	u32 result = RX_READ_NO_DATA;

	if (copy_from_user(&op, arg, sizeof(op)))
		return -EFAULT;
	channel = op.channel;
	if (channel > 1 || op.length != SDRDMA_WF_BYTES) {
		result = RX_READ_BAD_SIZE;
	} else if (op.destination) {
		wf = &s->wf[channel];
		copy = kmalloc(SDRDMA_WF_BYTES, GFP_KERNEL);
		if (!copy)
			return -ENOMEM;
		mutex_lock(&wf->lock);
		if (wf->ready) {
			memcpy(copy, wf->samples, SDRDMA_WF_BYTES);
			wf->ready = false;
			result = RX_READ_OK;
		}
		mutex_unlock(&wf->lock);
		if (result == RX_READ_OK && copy_to_user((void __user *)(unsigned long)op.destination,
							 copy, SDRDMA_WF_BYTES)) {
			kfree(copy);
			return -EFAULT;
		}
		kfree(copy);
	} else {
		result = RX_READ_BAD_SIZE;
	}
	op.result = result;
	return copy_to_user(arg, &op, sizeof(op)) ? -EFAULT : 0;
}

static long sdrdma_ioctl(struct file *file, unsigned int cmd, unsigned long arg)
{
	struct sdrdma_device *s = file->private_data;

	switch (cmd) {
	case RX_READ:
		return sdrdma_rx_read(s, (void __user *)arg);
	case WF_READ:
		return sdrdma_wf_read(s, (void __user *)arg);
	case RX_START:
		/* The original application currently leaves fpga_start_rx() stubbed.
		 * Do not invent a register write; report that activation is unsupported.
		 */
		return -EOPNOTSUPP;
	default:
		return -ENOTTY;
	}
}

static const struct file_operations sdrdma_fops = {
	.owner = THIS_MODULE,
	.open = sdrdma_open,
	.release = sdrdma_release,
	.unlocked_ioctl = sdrdma_ioctl,
#ifdef CONFIG_COMPAT
	.compat_ioctl = sdrdma_ioctl,
#endif
	.llseek = no_llseek,
};

static ssize_t stats_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	struct sdrdma_device *s = dev_get_drvdata(dev);
	ssize_t n;

	mutex_lock(&s->sound.lock);
	n = sysfs_emit(buf, "rx_irq=%llu rx_frames=%llu rx_queued=%u rx_drops=%llu rx_unstable=%llu ",
		       s->sound.irq_count, s->sound.captured, s->sound.count,
		       s->sound.dropped, s->sound.unstable);
	mutex_unlock(&s->sound.lock);
	mutex_lock(&s->wf[0].lock);
	n += sysfs_emit_at(buf, n, "wf0_irq=%llu wf0_frames=%llu wf0_ready=%u wf0_drops=%llu ",
			   s->wf[0].irq_count, s->wf[0].captured, s->wf[0].ready,
			   s->wf[0].dropped);
	mutex_unlock(&s->wf[0].lock);
	mutex_lock(&s->wf[1].lock);
	n += sysfs_emit_at(buf, n, "wf1_irq=%llu wf1_frames=%llu wf1_ready=%u wf1_drops=%llu\n",
			   s->wf[1].irq_count, s->wf[1].captured, s->wf[1].ready,
			   s->wf[1].dropped);
	mutex_unlock(&s->wf[1].lock);
	return n;
}
static DEVICE_ATTR_RO(stats);

static int sdrdma_get_reserved_resource(struct platform_device *pdev,
					struct resource *res)
{
	struct device_node *mem_np;
	int ret;

	mem_np = of_parse_phandle(pdev->dev.of_node, "memory-region", 0);
	if (!mem_np)
		mem_np = of_find_node_by_path(SDRDMA_RESERVED_PATH);
	if (!mem_np)
		return dev_err_probe(&pdev->dev, -ENODEV,
				     "no declared or profile-qualified reserved-memory region for SDR buffers\n");
	ret = of_address_to_resource(mem_np, 0, res);
	of_node_put(mem_np);
	if (ret)
		return dev_err_probe(&pdev->dev, ret,
				     "cannot resolve SDR reserved-memory resource\n");
	if (res->start != SDRDMA_EXPECTED_BASE ||
	    resource_size(res) < SDRDMA_WF1_OFFSET + SDRDMA_WF_WINDOW)
		return dev_err_probe(&pdev->dev, -EINVAL,
				     "reserved-memory range differs from the qualified V1.3 SDR profile\n");
	return 0;
}

static int sdrdma_probe(struct platform_device *pdev)
{
	struct sdrdma_device *s;
	struct resource res;
	int ret, i;

	ret = sdrdma_get_reserved_resource(pdev, &res);
	if (ret)
		return ret;
	s = devm_kzalloc(&pdev->dev, sizeof(*s), GFP_KERNEL);
	if (!s)
		return -ENOMEM;
	s->dev = &pdev->dev;
	s->window_size = resource_size(&res);
	s->window = devm_ioremap(&pdev->dev, res.start, s->window_size);
	if (!s->window)
		return -ENOMEM;
	s->sound.frames = devm_kcalloc(&pdev->dev, SDRDMA_RING_SLOTS,
				       sizeof(*s->sound.frames), GFP_KERNEL);
	if (!s->sound.frames)
		return -ENOMEM;
	for (i = 0; i < 2; i++) {
		s->wf[i].samples = devm_kmalloc(&pdev->dev, SDRDMA_WF_BYTES, GFP_KERNEL);
		if (!s->wf[i].samples)
			return -ENOMEM;
		mutex_init(&s->wf[i].lock);
	}
	mutex_init(&s->sound.lock);
	mutex_init(&s->lifecycle_lock);
	atomic_set(&s->opened, 0);
	platform_set_drvdata(pdev, s);
	for (i = 0; i < ARRAY_SIZE(s->irq); i++) {
		s->irq[i] = platform_get_irq(pdev, i);
		if (s->irq[i] < 0)
			return dev_err_probe(&pdev->dev, s->irq[i],
					     "required SDR IRQ %d is missing\n", i);
	}
	ret = devm_request_threaded_irq(&pdev->dev, s->irq[0], NULL,
					sdrdma_sound_irq_thread, IRQF_ONESHOT,
					"sdrdma-safe-rx", s);
	if (ret)
		return dev_err_probe(&pdev->dev, ret, "cannot request RX IRQ\n");
	for (i = 1; i < ARRAY_SIZE(s->irq); i++) {
		ret = devm_request_threaded_irq(&pdev->dev, s->irq[i], NULL,
						sdrdma_wf_irq_thread, IRQF_ONESHOT,
						i == 1 ? "sdrdma-safe-wf0" : "sdrdma-safe-wf1", s);
		if (ret)
			return dev_err_probe(&pdev->dev, ret,
					     "cannot request waterfall IRQ %d\n", i);
	}
	s->misc.minor = MISC_DYNAMIC_MINOR;
	s->misc.name = "sdrdma";
	s->misc.fops = &sdrdma_fops;
	s->misc.mode = 0600;
	ret = misc_register(&s->misc);
	if (ret)
		return dev_err_probe(&pdev->dev, ret, "cannot register /dev/sdrdma\n");
	dev_set_drvdata(s->misc.this_device, s);
	ret = device_create_file(s->misc.this_device, &dev_attr_stats);
	if (ret) {
		misc_deregister(&s->misc);
		return dev_err_probe(&pdev->dev, ret, "cannot create stats attribute\n");
	}
	dev_info(&pdev->dev,
		 "read-only OpenZynqSDR ABI ready: reserved=%pa+%pa IRQs=%d,%d,%d RX=%u WF=%u; RX_START unsupported\n",
		 &res.start, &s->window_size, s->irq[0], s->irq[1], s->irq[2],
		 SDRDMA_SOUND_BYTES, SDRDMA_WF_BYTES);
	return 0;
}

static int sdrdma_remove(struct platform_device *pdev)
{
	struct sdrdma_device *s = platform_get_drvdata(pdev);

	mutex_lock(&s->lifecycle_lock);
	if (atomic_read(&s->opened)) {
		mutex_unlock(&s->lifecycle_lock);
		return -EBUSY;
	}
	s->going_away = true;
	mutex_unlock(&s->lifecycle_lock);
	device_remove_file(s->misc.this_device, &dev_attr_stats);
	misc_deregister(&s->misc);
	return 0;
}

static const struct of_device_id sdrdma_of_match[] = {
	{ .compatible = SDRDMA_COMPATIBLE },
	{ }
};
MODULE_DEVICE_TABLE(of, sdrdma_of_match);

static struct platform_driver sdrdma_driver = {
	.probe = sdrdma_probe,
	.remove = sdrdma_remove,
	.driver = {
		.name = "sdrdma-safe",
		.of_match_table = sdrdma_of_match,
	},
};
module_platform_driver(sdrdma_driver);

MODULE_DESCRIPTION("Safe read-only OpenZynqSDR RX_READ/WF_READ ABI driver");
MODULE_AUTHOR("ZynqFlash Stage 17");
MODULE_LICENSE("GPL");
