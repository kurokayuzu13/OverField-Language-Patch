"""Strict YooAsset 2.0.0 manifest reader and lossless serializer."""
import struct

class Reader:
    def __init__(self, data):
        self.data, self.position = data, 0
    def read(self, fmt):
        size = struct.calcsize('<' + fmt)
        if self.position + size > len(self.data):
            raise ValueError('Truncated manifest')
        value = struct.unpack_from('<' + fmt, self.data, self.position)[0]
        self.position += size
        return value
    def text(self):
        length = self.read('H')
        end = self.position + length
        if end > len(self.data):
            raise ValueError('Truncated UTF-8')
        value = self.data[self.position:end].decode('utf-8')
        self.position = end
        return value
    def strings(self):
        return [self.text() for _ in range(self.read('H'))]
    def integers(self):
        return [self.read('i') for _ in range(self.read('H'))]

def parse(data):
    reader = Reader(data)
    if reader.read('I') != 0x594f4f:
        raise ValueError('Not a YooAsset manifest')
    result = {'version': reader.text()}
    if result['version'] != '2.0.0':
        raise ValueError('Unsupported manifest version')
    result['flags'] = [reader.read('B') for _ in range(3)]
    result['style'] = reader.read('i')
    for key in ['pipeline', 'package', 'revision']:
        result[key] = reader.text()
    result['assets'] = []
    for _ in range(reader.read('i')):
        result['assets'].append({'address': reader.text(), 'path': reader.text(),
            'guid': reader.text(), 'tags': reader.strings(), 'bundle': reader.read('i')})
    result['bundles'] = []
    for _ in range(reader.read('i')):
        result['bundles'].append({'name': reader.text(), 'unity_crc': reader.read('I'),
            'hash': reader.text(), 'crc': reader.text(), 'size': reader.read('q'),
            'encrypted': reader.read('B'), 'tags': reader.strings(), 'deps': reader.integers()})
    if reader.position != len(data):
        raise ValueError(f'Unparsed bytes at {reader.position}/{len(data)}')
    return result

def serialize(manifest):
    output = bytearray()
    def number(fmt, value):
        output.extend(struct.pack('<' + fmt, value))
    def text(value):
        raw = value.encode('utf-8'); number('H', len(raw)); output.extend(raw)
    def strings(values):
        number('H', len(values))
        for value in values: text(value)
    number('I', 0x594f4f); text(manifest['version'])
    for flag in manifest['flags']: number('B', flag)
    number('i', manifest['style'])
    for key in ['pipeline', 'package', 'revision']: text(manifest[key])
    number('i', len(manifest['assets']))
    for asset in manifest['assets']:
        for key in ['address', 'path', 'guid']: text(asset[key])
        strings(asset['tags']); number('i', asset['bundle'])
    number('i', len(manifest['bundles']))
    for bundle in manifest['bundles']:
        text(bundle['name']); number('I', bundle['unity_crc'])
        text(bundle['hash']); text(bundle['crc']); number('q', bundle['size'])
        number('B', bundle['encrypted']); strings(bundle['tags'])
        number('H', len(bundle['deps']))
        for dependency in bundle['deps']: number('i', dependency)
    return bytes(output)
