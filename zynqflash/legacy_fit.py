"""Qualify a SHA256 FIT locally, then add legacy-compatible SHA1 hash values.

Preserve offsets using legal FDT NOP tokens, allowing differential RAM upload.
The firmware package SHA256 remains the host-side integrity authority.
"""
import hashlib
import struct


def compatible_fit(data):
    blob=bytearray(data)
    if len(blob)<40:raise ValueError('truncated FIT header')
    header=struct.unpack_from('>10I',blob)
    magic,total,structure,strings,_,version,_,_,strings_size,structure_size=header
    if magic!=0xd00dfeed or total>len(blob) or version<16:
        raise ValueError('invalid FIT header')
    if structure+structure_size>total or strings+strings_size>total:
        raise ValueError('FIT block outside image')
    stack=[];props={};pos=structure;end=structure+structure_size;finished=False
    while pos<end:
        token=struct.unpack_from('>I',blob,pos)[0];pos+=4
        if token==1:
            stop=blob.find(0,pos,end)
            if stop<0:raise ValueError('unterminated FIT node')
            stack.append(blob[pos:stop].decode('ascii'));pos=(stop+4)&~3
        elif token==2:
            if not stack:raise ValueError('FIT node stack underflow')
            stack.pop()
        elif token==3:
            if pos+8>end:raise ValueError('truncated FIT property')
            length,nameoff=struct.unpack_from('>II',blob,pos);pos+=8
            if pos+length>end or nameoff>=strings_size:raise ValueError('FIT property outside block')
            nameend=blob.find(0,strings+nameoff,strings+strings_size)
            if nameend<0:raise ValueError('unterminated FIT property name')
            name=blob[strings+nameoff:nameend].decode('ascii')
            key=('/'.join(stack),name)
            if key in props:raise ValueError('duplicate FIT property')
            props[key]=(pos,length,pos-8)
            pos=(pos+length+3)&~3
        elif token==4:continue
        elif token==9:
            if stack:raise ValueError('unbalanced FIT tree')
            finished=True;break
        else:raise ValueError('invalid FIT token')
    if not finished:raise ValueError('FIT end token absent')
    converted=0
    for (node,name),(offset,length,property_header) in props.items():
        if name!='algo' or not node.startswith('/images/'):continue
        algorithm=bytes(blob[offset:offset+length]).rstrip(b'\0')
        if algorithm!=b'sha256':raise ValueError('expected SHA256 image hashes before legacy conversion')
        parent=node.rsplit('/',1)[0]
        payload=props.get((parent,'data'));value=props.get((node,'value'))
        if not payload or not value or value[1]!=32:raise ValueError('missing inline image or SHA256 value')
        payload_data=bytes(blob[payload[0]:payload[0]+payload[1]])
        if hashlib.sha256(payload_data).digest()!=blob[value[0]:value[0]+32]:
            raise ValueError('FIT SHA256 verification failed before conversion')
        # sha1\0 fits in the original eight-byte algorithm allocation.
        struct.pack_into('>I',blob,property_header,5)
        blob[offset:offset+((length+3)&~3)]=b'sha1\0'.ljust((length+3)&~3,b'\0')
        struct.pack_into('>I',blob,value[2],20)
        blob[value[0]:value[0]+20]=hashlib.sha1(payload_data).digest()
        blob[value[0]+20:value[0]+32]=struct.pack('>III',4,4,4)
        converted+=1
    if converted!=3:raise ValueError('expected kernel, DTB and ramdisk hashes')
    return bytes(blob)
