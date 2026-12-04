"""Physical ECC-aware slot and UBI writer, executed only from detached RAM root."""
from __future__ import annotations
import json
import shlex
import tempfile
import re
import time
from pathlib import Path
from .. import backup,firmware
from ..hardware.detect import inspect,qualify
from ..manifest import ManifestError,sha256_file

class FlashError(RuntimeError):pass

LEGACY_V12_CHAIN_SHA256 = 'e7ddbc312be323e632b068c2e03ff909abf0c22907fa7e62cd6c994e80c4079c'
LEGACY_V12_SCRIPT_SHA256 = 'a64fdad192c0b57d595e2f513120fb7ac501930f35011eabb1e3b010157983d0'
LEGACY_V12_SCRIPT_SIZE = 639

def q(s):return shlex.quote(str(s))

def nand_readback(ssh, device, offset, size, *, timeout=120):
    # Drain page padding so nanddump can report a failed read without SIGPIPE.
    script = (f'set -e; set -o pipefail; nanddump -q --bb=skipbad -s {offset} -l {size} '
              f'{q("/dev/" + device)} | {{ head -c {size} && cat >/dev/null; }} | sha256sum')
    output = ssh.run(script, timeout=timeout).split()
    if not output or not re.fullmatch(r'[0-9a-f]{64}', output[0]):
        raise FlashError(f'NAND readback produced no SHA-256: /dev/{device}, offset {offset}, size {size}')
    return output[0]

def qualify_boot_chain(ssh, profile, device, reference, *, allow_unknown=False, log=None):
    installation = profile.nand['installation']
    chain = installation['boot_chain']
    offset = chain['offset_bytes']
    size = reference['size']
    if not 0 < size <= chain['capacity_bytes']:
        raise FlashError('reference boot image exceeds preserved chain')
    digest = nand_readback(ssh, device, offset, size)
    if digest == reference['sha256']:
        return 'package-reference'
    # 1A cold boot verified the stock chain and these fixed NAND read ranges.
    ranges = {name: (slot['partition'], slot['offset_bytes'], slot['capacity_bytes'])
              for name, slot in installation['slots'].items()}
    # 4D cold boot reads this script and loads both Linux files from rootfs.
    # flash() separately verifies the preserved script against the package.
    if (profile.board_id == 'antminer-s9-xc7010-v1.2' and offset == 0
            and size == chain['capacity_bytes'] == 0x400000
            and ranges == {'boot-script': ('boot-area', 0x9c0000, 0x40000)}
            and installation['slots']['boot-script'].get('preserve_existing')
            and digest == LEGACY_V12_CHAIN_SHA256):
        return 'v1.2-legacy-sdr-ubifs-script'
    if (profile.board_id == 'antminer-s9-xc7010-v1.3' and offset == 0
            and chain['capacity_bytes'] == 0x400000 and ranges == {
                'kernel': ('boot-area', 0x1100000, 0x800000),
                'dtb': ('boot-area', 0x1020000, 0x20000),
            }):
        factory_digest = nand_readback(ssh, device, offset, chain['capacity_bytes'])
        if factory_digest == '838294ad3c7a541d3855835f67c5ad891ee127690fcfb20b1345f9add3787086':
            return 'v1.3-stock-2018-fixed-slots'
    if allow_unknown:
        # The SD installer preserves this area. A different miner firmware is
        # not a hardware mismatch, but successful NAND boot is not established.
        journal(log, 'unknown_boot_chain_preserved', device=device, offset_bytes=offset,
                size_bytes=size, sha256=digest, reference_sha256=reference['sha256'],
                nand_boot_verified=False)
        return 'unknown-preserved'
    raise FlashError(
        f'Загрузочная цепочка на /dev/{device} отличается от проверенных цепочек '
        f'{profile.board_id}. Размер проверки: {size} байт. '
        f"SHA-256 платы: {digest}. SHA-256 пакета: {reference['sha256']}."
    )

def journal(logfile,event,**data):
    if logfile is None:return
    path=Path(logfile);path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('a') as f:f.write(json.dumps({'time':time.time(),'event':event,**data},sort_keys=True)+'\n')

def enter_ram(ssh,*,timeout=90):
    info=inspect(ssh)
    if info.get('root_type') in {'tmpfs','rootfs'} and info.get('ram_state')=='ZYNQFLASH_RAM_READY':return
    ssh.guard_write()
    resource=Path(__file__).parents[1]/'resources/enter-ram.sh'
    ssh.upload(resource,'/run/zynqflash-enter-ram.sh')
    # SSH dies while PID 1 re-execs; local controller reconnects and proves detach.
    try:ssh.run('nohup sh /run/zynqflash-enter-ram.sh >/dev/console 2>&1 </dev/null &',mutate=True,timeout=5)
    except Exception:pass
    end=time.monotonic()+timeout;last=''
    while time.monotonic()<end:
        time.sleep(2)
        try:
            info=inspect(ssh)
            if info.get('root_type') in {'tmpfs','rootfs'} and info.get('ram_state')=='ZYNQFLASH_RAM_READY':return
            last=str(info.get('ram_state'))
        except Exception as e:last=str(e)
    raise FlashError('RAM transition not proven; no erase permitted: '+last)

def require_ram(ssh):
    info=inspect(ssh)
    if info.get('root_type') not in {'tmpfs','rootfs'} or info.get('ram_state')!='ZYNQFLASH_RAM_READY':raise FlashError('flash requires verified RAM root with detached old UBIFS')
    if ssh.run('ls /sys/class/ubi/ubi[0-9]/mtd_num 2>/dev/null || true').strip():raise FlashError('UBI still attached; refuse erase')
    return info

def check_images(profile,directory,data):
    from .plan import _validate_ubi_image
    _validate_ubi_image(Path(directory)/'rootfs.ubi',profile)
    install=profile.nand['installation'];part=profile.nand['partitions'][install['root_partition']]
    if (Path(directory)/'rootfs.ubi').stat().st_size>part['size_bytes']:raise FlashError('UBI image exceeds root partition')
    erase=profile.nand['geometry']['eraseblock_bytes'];intervals=[]
    for name,slot in install['slots'].items():
        p=Path(directory)/slot['artifact'];start=slot['offset_bytes'];cap=slot['capacity_bytes'];parent=profile.nand['partitions'][slot['partition']]
        if not p.is_file() or p.stat().st_size>cap:raise FlashError('slot image missing or too large: '+name)
        end=start+((p.stat().st_size+erase-1)//erase)*erase
        chain=install['boot_chain']
        if start < chain['offset_bytes']+chain['capacity_bytes'] and end > chain['offset_bytes']:raise FlashError('slot overlaps preserved BootROM/FSBL/U-Boot range')
        if parent.get('read_only'):raise FlashError('slot overlaps a preserved partition')
        if start%erase or start<parent['offset_bytes'] or end>min(parent['offset_bytes']+parent['size_bytes'],start+cap):raise FlashError('slot erase range outside profile bounds')
        intervals.append((start,end,name))
    for a,b in zip(sorted(intervals),sorted(intervals)[1:]):
        if a[1]>b[0]:raise FlashError('slot erase ranges overlap')
    return intervals

def write_slot(ssh,mtd,offset,image,remote):
    size=Path(image).stat().st_size;erase=mtd['erasesize'];blocks=(size+erase-1)//erase
    if offset<0 or offset%erase or offset+blocks*erase>mtd['size']:raise FlashError('physical slot outside measured MTD')
    if not mtd['flags']&0x400:raise FlashError('target MTD is read-only')
    ssh.upload(image,remote)
    ssh.run(f'set -e; flash_erase /dev/{mtd["device"]} {offset} {blocks}; nandwrite -k -p -s {offset} /dev/{mtd["device"]} {q(remote)}',timeout=300,mutate=True)
    # nanddump rounds length to a page. Hash only input bytes, preserving exact size.
    if nand_readback(ssh,mtd['device'],offset,size,timeout=180)!=sha256_file(Path(image)):
        raise FlashError(f'slot readback hash mismatch: /dev/{mtd["device"]}, offset {offset}, size {size}')

def flash(ssh,profile,directory,*,apply=False,backup_dir=None,log=None,audit_tool=None,data_snapshot=None,
          allow_reformat=True,inherit_access=True,reset_data=False,allow_unknown_boot_chain=False):
    log=log or Path('logs/stage14-flash.jsonl');data=firmware.verify(directory,profile);check_images(profile,directory,data)
    info=inspect(ssh);measured=qualify(profile,info)
    boot=Path(directory)/'boot-image.bin';m=measured['boot-area'];size=boot.stat().st_size
    boot_compatibility=qualify_boot_chain(ssh,profile,m['device'],{'size':size,'sha256':sha256_file(boot)},
                                        allow_unknown=allow_unknown_boot_chain,log=log)
    for slot in profile.nand['installation']['slots'].values():
        if not slot.get('preserve_existing'):continue
        image=Path(directory)/slot['artifact'];m=measured[slot['partition']]
        off=slot['offset_bytes']-m['offset'];n=image.stat().st_size
        digest=nand_readback(ssh,m['device'],off,n)
        if digest!=sha256_file(image):raise FlashError('required existing bootstrap slot mismatch; use a qualified RAM installer')
    live_layout=info.get('partition_layout','current')
    plan={'profile':profile.board_id,'variant':data['variant'],'root_partition':profile.nand['installation']['root_partition'],'storage_layout':data.get('storage_layout'),'slots':profile.nand['installation']['slots'],'boot_chain':'preserved','live_partition_layout':live_layout,'layout_transition_required':live_layout!='current','apply':apply}
    journal(log,'preflight',plan=plan,inventory=info,boot_compatibility=boot_compatibility)
    if not apply:return plan
    if live_layout!='current':raise FlashError('NAND map migration requires zynqflash install with the qualified UART RAM bootstrap; direct flash refuses the legacy MTD view')
    ssh.guard_write();enter_ram(ssh);info=require_ram(ssh);measured=qualify(profile,info)
    if not audit_tool:raise FlashError('physical bad-block audit tool is required for applying firmware')
    if backup_dir is None:raise FlashError('automatic backup destination is required')
    saved=backup.acquire(ssh,profile,backup_dir,audit_tool=audit_tool,log=log,
                         known_test_page=boot_compatibility=='v1.2-legacy-sdr-ubifs-script')
    if not saved['whole_nand_covered'] and profile.board_id.endswith('v1.3'):raise FlashError('NAND backup incomplete')
    for dev,m in saved['bad_block_maps'].items():
        if m['bad_blocks'] is None:raise FlashError('bad-block map unavailable')
    post={m['device']:m for m in saved.get('post_read_inventory',{}).get('mtd',[])}
    for m in saved['inventory'].get('mtd',[]):
        measured_post=post.get(m['device'])
        if measured_post is None or measured_post.get('ecc_failures') is None:
            raise FlashError('NAND ECC status unavailable for '+m['device'])
        test_page=saved.get('verified_protected_test_page',{})
        if measured_post['ecc_failures'] and test_page.get('device')!=m['device']:
            raise FlashError('uncorrectable NAND ECC errors on '+m['device'])
    root_name=profile.nand['installation']['root_partition']
    root_dev=next(m['device'] for m in saved['inventory']['mtd'] if m['name']==root_name)
    if len(saved['bad_block_maps'][root_dev]['bad_blocks'])>int(profile.nand['installation'].get('ubi_bad_peb_reserve',40)):
        raise FlashError('root UBI bad blocks exceed the profile reserve')
    journal(log,'nand_health_checked',ecc_failures=0,verified_protected_test_page=saved.get('verified_protected_test_page'),
            corrected_bits={m['device']:max(0, post[m['device']]['corrected_bits']-m['corrected_bits'])
                            for m in saved['inventory']['mtd'] if m.get('corrected_bits') is not None
                            and post[m['device']].get('corrected_bits') is not None},
            bad_blocks={dev:len(row['bad_blocks']) for dev,row in saved['bad_block_maps'].items()})
    install=profile.nand['installation'];root=measured[install['root_partition']]
    from ..storage import validate_live_mtd
    validate_live_mtd(profile,info)
    # Fixed-offset kernel/DTB slots cannot silently shift through a bad block.
    for name,slot in install['slots'].items():
        m=measured[slot['partition']];relative=slot['offset_bytes']-m['offset'];end=relative+slot['capacity_bytes']
        if any(relative//m['erasesize']<=b<(end+m['erasesize']-1)//m['erasesize'] for b in saved['bad_block_maps'][m['device']]['bad_blocks']):raise FlashError('bad block in fixed boot slot '+name)
    if not root['flags']&0x400:raise FlashError('root MTD is read-only')
    ssh.run('mkdir -p /run/zynqflash; chmod 700 /run/zynqflash',mutate=True)
    ssh.upload(Path(directory)/'rootfs.ubi','/run/zynqflash/rootfs.ubi')
    ssh.upload(Path(directory)/'rootfs.ubifs','/run/zynqflash/rootfs.ubifs')
    storage=data.get('storage_layout') or {}
    data_volume=storage.get('data_volume')
    journal(log,'backup_verified',path=str(backup_dir))
    write_started=False
    try:
        # Attach first and update only rootfs whenever volume geometry matches.
        # The data volume is never supplied to ubiupdatevol.
        device_index=root['device'][3:]
        if not reset_data:
            ssh.run(f'ubiattach /dev/ubi_ctrl -m {device_index} -O {profile.nand["ubi_geometry_observed"]["vid_header_offset"]}',timeout=120,mutate=True,check=False)
        def volume_bytes(name):
            out=ssh.run('ubinfo -d 0 -N '+name,timeout=30,check=False)
            match=re.search(r'Size:\s*[0-9,]+ LEBs?\s*\(([0-9,]+) bytes\b',out)
            return int(match.group(1).replace(',','')) if match else None
        old_root_bytes=volume_bytes('rootfs') if not reset_data else None
        old_data_bytes=volume_bytes('data') if not reset_data else None
        data_source=ssh.run('if [ -d /data ]; then cd /data && find . -type f ! -name .zynqflash-data-v1 -exec sha256sum {} \\; | sort; else true; fi',timeout=120)
        if data_snapshot:
            archive=Path(data_snapshot['path']);manifest=data_snapshot['manifest']
            if archive.stat().st_size!=manifest['size_bytes'] or sha256_file(archive)!=manifest['sha256']:
                raise FlashError('host /data snapshot failed size/SHA256 verification')
            remote='/run/zynqflash/data-snapshot.tar'
            ssh.upload(archive,remote)
            remote_hash=ssh.run('sha256sum '+q(remote)).split()[0]
            if remote_hash!=manifest['sha256']:raise FlashError('RAM /data snapshot upload SHA256 mismatch')
            data_source=manifest['file_hashes']
            journal(log,'data_snapshot_staged',sha256=manifest['sha256'],size_bytes=manifest['size_bytes'])
        image_bytes=Path(directory,'rootfs.ubifs').stat().st_size
        wanted_data_bytes=data_volume['volume_bytes'] if data_volume else None
        wanted_root_bytes=int(storage.get('rootfs_volume_bytes',0))
        inplace=(not reset_data and old_root_bytes is not None and old_root_bytes>=max(image_bytes,wanted_root_bytes) and
                 ((wanted_data_bytes is not None and old_data_bytes==wanted_data_bytes) or
                  (wanted_data_bytes is None and old_data_bytes is not None) or
                  (wanted_data_bytes is None and old_data_bytes is None)))
        if inplace and not inherit_access:
            # Offline installs may start from unfamiliar UBI contents. Validate
            # that the engine's fixed device node really names rootfs.
            attached=ssh.run('cat /sys/class/ubi/ubi0/mtd_num /sys/class/ubi/ubi0_0/name '
                             '2>/dev/null || true').splitlines()
            inplace=attached==[device_index,'rootfs']
        if not inplace and not allow_reformat:
            ssh.run(f'ubidetach /dev/ubi_ctrl -m {device_index}',mutate=True,check=False)
            raise FlashError('root/data volumes do not fit an in-place update; explicit reinitialization required')
        if not inherit_access and inplace and old_data_bytes is not None:
            data_source=ssh.run('set -e; set -o pipefail; mkdir -p /mnt/zynqflash-data; '
                'mount -t ubifs -o ro ubi0:data /mnt/zynqflash-data; '
                'trap "umount /mnt/zynqflash-data" EXIT; cd /mnt/zynqflash-data; '
                'find . -type f ! -name .zynqflash-data-v1 -exec sha256sum {} \\; | sort; cd /',
                timeout=120,mutate=True)
        if inplace:
            write_started=True
            journal(log,'writing_nand',size_bytes=image_bytes)
            ssh.run('ubiupdatevol /dev/ubi0_0 /run/zynqflash/rootfs.ubifs',timeout=600,mutate=True)
            if old_data_bytes is not None:
                checked=ssh.run('mkdir -p /mnt/zynqflash-data; mount -t ubifs ubi0:data /mnt/zynqflash-data; cd /mnt/zynqflash-data && find . -type f ! -name .zynqflash-data-v1 -exec sha256sum {} \\; | sort',timeout=120,mutate=True)
                ssh.run('umount /mnt/zynqflash-data',mutate=True)
                if checked!=data_source:raise FlashError('persistent /data integrity changed during rootfs-only update')
                journal(log,'data_integrity_verified',files=sum(1 for line in checked.splitlines() if line.strip()))
            journal(log,'root_volume_updated',data_volume_preserved=old_data_bytes is not None,
                    data_volume_bytes=old_data_bytes)
        else:
            ssh.run(f'set -e; for device in /sys/class/ubi/ubi[0-9]*/mtd_num; do '
                    f'[ -r "$device" ] || continue; [ "$(cat "$device")" != {device_index} ] || '
                    f'ubidetach /dev/ubi_ctrl -m {device_index}; done',timeout=60,mutate=True)
            # The RAM installer carries a byte-for-byte copy of mounted /data.
            # Hash it before any format, then restore and compare after attach.
            if not reset_data and not data_volume and data_source.strip():
                raise FlashError('package disables /data but user data exists; refusing destructive layout change')
            if data_volume and not reset_data:
                used=ssh.run('if [ -d /data ]; then du -sk /data | cut -f1; else echo 0; fi',timeout=30).strip()
                if int(used or 0)*1024 > data_volume['volume_bytes']*9//10:
                    raise FlashError('existing /data exceeds safe capacity of requested size')
            write_started=True
            format_args=f'-s {root["writesize"]} -O {profile.nand["ubi_geometry_observed"]["vid_header_offset"]} -f /run/zynqflash/rootfs.ubi'
            if hasattr(ssh, 'format_ubi'):
                def report(count):
                    journal(log,'writing_nand',processed_bytes=count,total_bytes=root['size'])
                report(0)
                ssh.format_ubi(f'exec ubiformat /dev/{root["device"]} -y {format_args}',
                               root['size'], root['erasesize'], report)
            else:
                journal(log,'writing_nand',size_bytes=Path(directory,'rootfs.ubi').stat().st_size)
                ssh.run(f'ubiformat /dev/{root["device"]} -y -q {format_args}',timeout=600,mutate=True)
            ssh.run(f'ubiattach /dev/ubi_ctrl -m {device_index} -O {profile.nand["ubi_geometry_observed"]["vid_header_offset"]}',timeout=120,mutate=True)
            journal(log,'root_ubi_recreated',data_migration=bool(data_volume) and not reset_data,old_data_volume_bytes=old_data_bytes)
            if data_volume and not reset_data:
                migration='''set -e
mkdir -p /mnt/zynqflash-data
mount -t ubifs ubi0:data /mnt/zynqflash-data
d=/mnt/zynqflash-data
mkdir -p "$d/config/zynqflash" "$d/websdr" "$d/profiles" "$d/bookmarks" "$d/apps" "$d/hardware" "$d/radio" "$d/events"
if [ -f /run/zynqflash/data-snapshot.tar ]; then tar -xf /run/zynqflash/data-snapshot.tar -C "$d"; elif [ -d /data ]; then cp -a /data/. "$d/"; fi
sync
'''
                ssh.run(migration,timeout=180,mutate=True)
                restored=ssh.run('cd /mnt/zynqflash-data && find . -type f ! -name .zynqflash-data-v1 -exec sha256sum {} \\; | sort',timeout=120)
                if restored!=data_source:
                    raise FlashError('persistent data file integrity mismatch after migration')
                journal(log,'data_migration_verified',files=sum(1 for line in data_source.splitlines() if line.strip()))
                legacy='set -e; d=/mnt/zynqflash-data; if [ ! -e "$d/.zynqflash-data-v1" ]; then [ ! -d /etc/websdr ] || { [ -n "$(ls -A "$d/websdr" 2>/dev/null)" ] || cp -a /etc/websdr/. "$d/websdr/"; }; [ ! -d /etc/zynqflash/user ] || { [ -n "$(ls -A "$d/config/zynqflash" 2>/dev/null)" ] || cp -a /etc/zynqflash/user/. "$d/config/zynqflash/"; }; : > "$d/.zynqflash-data-v1"; fi; sync'
                ssh.run(legacy,timeout=120,mutate=True)
                ssh.run('umount /mnt/zynqflash-data',mutate=True)
        journal(log,'reading_nand',processed_bytes=0,total_bytes=image_bytes)
        # Volume readback hashes the actual rootfs payload, independently of /data.
        if hasattr(ssh, 'hash_volume'):
            digest=ssh.hash_volume('/dev/ubi0_0',image_bytes,
                lambda count: journal(log,'reading_nand',processed_bytes=count,total_bytes=image_bytes))
        else:
            digest=ssh.run(f'head -c {image_bytes} /dev/ubi0_0 | sha256sum',timeout=120).split()[0]
        if digest!=sha256_file(Path(directory)/'rootfs.ubifs'):raise FlashError('UBIFS logical volume readback hash mismatch')
        journal(log,'ubifs_readback_ok',sha256=digest)
        journal(log,'slots_verifying')
        for name,slot in install['slots'].items():
            if slot.get('preserve_existing'):
                journal(log,'slot_preserved',slot=name)
                continue
            m=measured[slot['partition']]
            write_slot(ssh,m,slot['offset_bytes']-m['offset'],Path(directory)/slot['artifact'],'/run/zynqflash/'+slot['artifact'])
            journal(log,'slot_readback_ok',slot=name)
        row=next(r for r in data['artifacts'] if r['file']=='rootfs.ubifs')
        digest=ssh.run(f'head -c {row["size_bytes"]} /dev/ubi0_0 | sha256sum',timeout=120).split()[0]
        if digest!=row['sha256']:raise FlashError('UBIFS logical volume readback hash mismatch')
        journal(log,'ubifs_readback_ok',sha256=digest)
        # Preserve access and user configuration separately from immutable package inputs.
        journal(log,'finalizing_installation')
        script='''set -ex
r=/mnt/zynqflash-root
d=/mnt/zynqflash-data
root_mounted=
data_mounted=
cleanup() {
    rc=$?
    if [ -n "$data_mounted" ]; then umount "$d" || true; fi
    if [ -n "$root_mounted" ]; then umount "$r" || true; fi
    exit "$rc"
}
trap cleanup EXIT
mkdir -p /mnt/zynqflash-root
mount -t ubifs ubi0:rootfs "$r"
root_mounted=1
'''
        if inherit_access:script+='''
mkdir -p "$r/etc/dropbear" "$r/root/.ssh" "$r/etc/zynqflash"
cp -a /etc/dropbear/. "$r/etc/dropbear/"
cp -a /root/.ssh/. "$r/root/.ssh/"
chmod 700 "$r/root/.ssh"
[ ! -f "$r/root/.ssh/authorized_keys" ] || chmod 600 "$r/root/.ssh/authorized_keys"
cp /etc/network/interfaces "$r/etc/network/interfaces"
'''
        if inherit_access and data['variant']=='sdr' and not data_volume:script+='''
if [ -d /etc/websdr ]; then cp -a /etc/websdr/. "$r/etc/websdr/"; fi
'''
        if data_volume and data['variant']=='sdr':script+='''
mkdir -p "$d"
mount -t ubifs ubi0:data "$d"
data_mounted=1
mkdir -p "$d/websdr"
if [ ! -s "$d/websdr/websdr.json" ]; then
    if [ -L "$r/etc/websdr" ] || [ ! -s "$r/etc/websdr/websdr.json" ]; then
        echo 'SDR package is missing its default WebSDR configuration' >&2
        exit 1
    fi
    # BusyBox cp -n skips an existing destination directory as a whole.
    for entry in "$r/etc/websdr/"* "$r/etc/websdr/".[!.]* "$r/etc/websdr/"..?*; do
        [ -e "$entry" ] || [ -L "$entry" ] || continue
        cp -a -n "$entry" "$d/websdr/"
    done
    if [ ! -s "$d/websdr/websdr.json" ]; then
        rm -f "$d/websdr/websdr.json"
        cp -a "$r/etc/websdr/websdr.json" "$d/websdr/websdr.json"
    fi
    test -s "$d/websdr/websdr.json"
fi
sync
umount "$d"
data_mounted=
'''
        if data_volume:script+='''
mkdir -p "$r/etc/init.d"
rm -rf "$r/etc/websdr"
ln -s /data/websdr "$r/etc/websdr"
mkdir -p "$r/etc/zynqflash"
rm -rf "$r/etc/zynqflash/user"
ln -s /data/config/zynqflash "$r/etc/zynqflash/user"
'''
        else:script+='''
[ ! -d /etc/zynqflash/user ] || cp -a /etc/zynqflash/user "$r/etc/zynqflash/"
'''
        if not inherit_access and ssh.run('test ! -x /usr/bin/zynqflash-local-ssh || echo enabled').strip()=='enabled':
            script+='''
test -x "$r/usr/sbin/dropbear"
cp -p /usr/sbin/dropbear "$r/usr/sbin/dropbear"
cp -p /usr/bin/zynqflash-local-ssh /usr/bin/zynqflash-ssh-password /usr/bin/zynqflash-ssh-key "$r/usr/bin/"
cp -p /etc/init.d/S50dropbear "$r/etc/init.d/S50dropbear"
sed -i 's/^root::/root:*:/' "$r/etc/shadow"
'''
        script+='''
sync
cat "$r/etc/zynqflash/installation.json"
umount "$r"
root_mounted=
ubidetach /dev/ubi_ctrl -d 0
'''
        try:
            ssh.run(script,timeout=120,mutate=True)
        except Exception as exc:
            raise FlashError('Не удалось завершить настройку NAND после проверки записи: '+str(exc)) from exc
        journal(log,'installation_verified',variant=data['variant'])
        return {**plan,'backup':str(backup_dir),'verified':True}
    except Exception as exc:
        journal(log,'flash_failed',error=str(exc),recovery_backup=str(backup_dir))
        if not write_started:
            ssh.run('ubidetach /dev/ubi_ctrl -d 0 2>/dev/null || true',mutate=True,check=False)
            raise
        # Keep RAM SSH alive. Recovery uses checked ECC-aware slices, not raw OOB replay.
        try:
            restore(ssh,profile,backup_dir,log=log,audit_tool=audit_tool)
            journal(log,'automatic_rollback_verified')
        except Exception as rollback:
            journal(log,'rollback_failed',error=str(rollback))
        raise FlashError('flash failed; see transaction journal and recovery backup: '+str(exc)) from exc

def restore(ssh,profile,directory,*,log=None,audit_tool=None):
    saved=backup.verify(directory,log=log)
    if saved['board_profile']!=profile.board_id:raise FlashError('recovery profile mismatch')
    info=inspect(ssh)
    if info.get('root_type') not in {'tmpfs','rootfs'} or info.get('ram_state')!='ZYNQFLASH_RAM_READY':raise FlashError('recovery requires RAM root')
    ssh.run('umount /mnt/zynqflash-data 2>/dev/null || true; umount /mnt/zynqflash-root 2>/dev/null || true; ubidetach /dev/ubi_ctrl -d 0 2>/dev/null || true; rm -f /run/zynqflash/rootfs.ubi',mutate=True)
    info=require_ram(ssh);measured=qualify(profile,info);install=profile.nand['installation']
    for row in saved['files']:
        if 'mtd' not in row:continue
        old=row['mtd'];new=measured.get(old['name'])
        if not new or new['offset']!=old['offset'] or new['size']!=old['size']:raise FlashError('recovery physical layout changed')
        if saved['bad_block_maps'][old['device']]['bad_blocks']!=[]:raise FlashError('automatic recovery with bad-block relocation is unqualified; use RAM recovery investigation')
    if not measured[install['root_partition']]['flags'] & 0x400:raise FlashError('recovery root is read-only')
    for slot in install['slots'].values():
        parent=measured.get(slot['partition'])
        if parent is None:raise FlashError('recovery slot has no measured MTD')
        if not slot.get('preserve_existing') and not parent['flags'] & 0x400:raise FlashError('recovery slot is read-only')
    if audit_tool:
        ssh.upload(audit_tool,'/run/zynqflash-badblocks')
        ssh.run('chmod 700 /run/zynqflash-badblocks',mutate=True)
    for m in measured.values():
        report=ssh.run('/run/zynqflash-badblocks /dev/'+m['device'],timeout=120)
        if not report.rstrip().endswith('bad_blocks=0'):raise FlashError('current bad-block map differs; automatic recovery refused')
    ssh.run('umount /mnt/zynqflash-data 2>/dev/null || true; umount /mnt/zynqflash-root 2>/dev/null || true; ubidetach /dev/ubi_ctrl -d 0 2>/dev/null || true; mkdir -p /run/zynqflash',mutate=True)
    root_size=measured[install['root_partition']]['size']
    total=root_size+sum(slot['capacity_bytes'] for slot in install['slots'].values() if not slot.get('preserve_existing'))
    journal(log,'restoring_nand',processed_bytes=0,total_bytes=total)
    with tempfile.TemporaryDirectory() as tmp:
        name=install['root_partition'];m=measured[name];row=next(r for r in saved['files'] if r.get('mtd',{}).get('name')==name)
        main=Path(tmp)/'root-main.bin';backup.main_area(directory,row,main)
        write_slot(ssh,m,0,main,'/run/zynqflash/restore-root.bin')
        completed=root_size
        journal(log,'restoring_nand',processed_bytes=completed,total_bytes=total)
        for slot in install['slots'].values():
            if slot.get('preserve_existing'):continue
            m=measured[slot['partition']];row=next(r for r in saved['files'] if r.get('mtd',{}).get('name')==slot['partition'])
            main=Path(tmp)/slot['artifact'];offset=slot['offset_bytes']-m['offset']
            backup.main_area(directory,row,main,offset=offset,length=slot['capacity_bytes'])
            write_slot(ssh,m,offset,main,'/run/zynqflash/restore-slot.bin')
            completed+=slot['capacity_bytes']
            journal(log,'restoring_nand',processed_bytes=completed,total_bytes=total)
    if log:journal(log,'recovery_readback_verified')
