"""Measured inventory and explicit-profile qualification; no inferred PCB silkscreen."""
from __future__ import annotations
from ..profile import ProfileError
SCRIPT = r'''
printf 'compatible|'; tr '\000' ' ' </proc/device-tree/compatible; echo
printf 'memtotal_kib|'; awk '/^MemTotal:/ {print $2}' /proc/meminfo
printf 'root|'; awk '$2=="/" {print $1 "|" $3}' /proc/mounts
printf 'cmdline|'; cat /proc/cmdline
printf 'ram_state|'; cat /run/zynqflash-state 2>/dev/null || echo absent
printf 'mmc|'; ls /sys/class/block 2>/dev/null | grep '^mmcblk' | tr '\n' ' '; echo
for d in /sys/class/mtd/mtd[0-9]*; do
 [ -r "$d/name" ] || continue
 printf 'mtd|%s' "${d##*/}"
 for f in name offset size erasesize writesize oobsize ecc_strength ecc_step_size flags ecc_failures corrected_bits; do
  printf '|'; cat "$d/$f" 2>/dev/null | tr -d '\n'
 done
 echo
done
'''
FIELDS = ['device','name','offset','size','erasesize','writesize','oobsize','ecc_strength','ecc_step_size','flags','ecc_failures','corrected_bits']
def inspect(ssh):
    result = {'mtd': [], 'pcb_revision_identified': False}
    for line in ssh.run(SCRIPT).splitlines():
        fields = line.split('|'); key=fields.pop(0)
        if key=='mtd':
            row=dict(zip(FIELDS,fields))
            for k in FIELDS[2:]:
                try: row[k]=int(row[k],0) if row[k].startswith('0x') else int(row[k])
                except (ValueError,KeyError): raise ProfileError('missing measured NAND attribute '+k)
            result['mtd'].append(row)
        elif key=='root': result['root_source'],result['root_type']=fields
        else: result[key]='|'.join(fields)
    return result

def qualify(profile, info):
    ident=profile.data['identification']; mem=profile.data['memory'];g=profile.nand['geometry']
    if not any(c in info.get('compatible','').split() for c in ident['compatible']): raise ProfileError('SoC compatible mismatch')
    kib=int(info['memtotal_kib'])
    if not mem['runtime_memtotal_kib_min']<=kib<=mem['runtime_memtotal_kib_max']: raise ProfileError('measured RAM does not match profile')
    measured={m['name']:m for m in info['mtd']}
    if len(measured)!=len(info['mtd']): raise ProfileError('duplicate MTD labels')
    for name,part in profile.nand['partitions'].items():
        # V1.2 historical tail is deliberately outside exposed partitions.
        if name=='reserved-tail' and name not in measured: continue
        if name not in measured: raise ProfileError('missing physical MTD partition '+name)
        m=measured[name]
        for key,want in [('offset',part['offset_bytes']),('size',part['size_bytes']),('erasesize',g['eraseblock_bytes']),('writesize',g['page_data_bytes']),('oobsize',g['oob_bytes'])]:
            if m[key]!=want: raise ProfileError(f'{name}: measured {key}={m[key]} differs from profile {want}')
        ecc=profile.nand['ecc']
        if m['ecc_strength']!=ecc['strength_bits'] or m['ecc_step_size']!=ecc['step_bytes']: raise ProfileError('measured ECC geometry mismatch')
        if m['ecc_failures']: raise ProfileError('uncorrectable ECC failures recorded on '+name)
    return measured
