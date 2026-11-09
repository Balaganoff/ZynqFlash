/* Read-only physical bad-block map through MEMGETBADBLOCK. */
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>
#include <mtd/mtd-user.h>

int main(int argc, char **argv)
{
    const char *path = argc > 1 ? argv[1] : "/dev/mtd0ro";
    struct mtd_info_user info;
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) { perror("open"); return 2; }
    if (ioctl(fd, MEMGETINFO, &info) < 0) { perror("MEMGETINFO"); return 2; }
    if (!info.erasesize || info.size % info.erasesize) {
        fprintf(stderr, "invalid geometry: size=%" PRIu32 " erase=%" PRIu32 "\n",
                info.size, info.erasesize);
        return 2;
    }
    printf("size=0x%08" PRIx32 " erase=0x%08" PRIx32 " blocks=%" PRIu32 "\n",
           info.size, info.erasesize, info.size / info.erasesize);
    uint32_t bad = 0;
    for (uint32_t off = 0; off < info.size; off += info.erasesize) {
        loff_t pos = off;
        int rc = ioctl(fd, MEMGETBADBLOCK, &pos);
        if (rc < 0) {
            fprintf(stderr, "MEMGETBADBLOCK failed at 0x%08" PRIx32 ": %s\n",
                    off, strerror(errno));
            close(fd);
            return 3;
        }
        if (rc == 1) {
            printf("bad block=%" PRIu32 " offset=0x%08" PRIx32 "\n",
                   off / info.erasesize, off);
            bad++;
        }
    }
    printf("bad_blocks=%" PRIu32 "\n", bad);
    close(fd);
    return 0;
}
