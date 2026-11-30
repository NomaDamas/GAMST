"""Exact ONNX graph rewrites that let Apple's CoreML execution provider take a whole model (no weight is changed).

ONNX Runtime's CoreML execution provider refuses a ``Gather`` with a scalar index on data of rank 5 ("Gather with
scalar 'indices' supports 'data' rank up to 4"). Vision transformers exported from PyTorch have three of them in
every attention block: ``qkv.reshape(B, N, 3, H, D).permute(2, 0, 3, 1, 4)`` then ``q, k, v = qkv[0], qkv[1], qkv[2]``.
Each refused node splits the graph: LVFace-B became 25 CoreML partitions with the CPU between them (measured,
docs/measurements/identity-coreml-2026-11-30.md). :func:`split_rank5_gathers` replaces each such node with
``Slice`` (``index .. index + 1`` on the same axis) and ``Squeeze`` of that axis: the same elements, in the same order,
with no arithmetic, so the output is bit-identical; the weights (initializers) are not touched.

The rewrite reads and writes the ONNX protobuf with a minimal schema of only the fields it needs (built at import
from ``google.protobuf``, which ONNX Runtime already depends on; the ``onnx`` package is not needed). Every other
field is kept as protobuf unknown fields and written back unchanged.
"""
from __future__ import annotations

from functools import lru_cache

COREML_CACHE_KEY = 'COREML_CACHE_KEY'     # ONNX Runtime's CoreML cache key, read from the model's metadata


@lru_cache(maxsize=1)
def _classes():
    from google.protobuf import descriptor_pb2, descriptor_pool, message_factory
    F = descriptor_pb2.FieldDescriptorProto
    file = descriptor_pb2.FileDescriptorProto(name='gamst_onnx_subset.proto', package='gamst_onnx_subset', syntax='proto2')

    def message(name, fields):
        item = file.message_type.add(name=name)
        for number, field, kind, label, type_name in fields:
            entry = item.field.add(name=field, number=number, type=kind, label=label)
            if type_name:
                entry.type_name = '.gamst_onnx_subset.' + type_name
    one, many = F.LABEL_OPTIONAL, F.LABEL_REPEATED
    message('Tensor', [(1, 'dims', F.TYPE_INT64, many, None), (2, 'data_type', F.TYPE_INT32, one, None),
                       (7, 'int64_data', F.TYPE_INT64, many, None), (5, 'int32_data', F.TYPE_INT32, many, None),
                       (8, 'name', F.TYPE_STRING, one, None), (9, 'raw_data', F.TYPE_BYTES, one, None)])
    message('Attribute', [(1, 'name', F.TYPE_STRING, one, None), (3, 'i', F.TYPE_INT64, one, None),
                          (5, 't', F.TYPE_MESSAGE, one, 'Tensor'), (8, 'ints', F.TYPE_INT64, many, None),
                          (20, 'type', F.TYPE_INT32, one, None)])
    message('Node', [(1, 'input', F.TYPE_STRING, many, None), (2, 'output', F.TYPE_STRING, many, None),
                     (3, 'name', F.TYPE_STRING, one, None), (4, 'op_type', F.TYPE_STRING, one, None),
                     (5, 'attribute', F.TYPE_MESSAGE, many, 'Attribute'), (7, 'domain', F.TYPE_STRING, one, None)])
    message('Graph', [(1, 'node', F.TYPE_MESSAGE, many, 'Node'), (5, 'initializer', F.TYPE_MESSAGE, many, 'Tensor')])
    message('OpsetId', [(1, 'domain', F.TYPE_STRING, one, None), (2, 'version', F.TYPE_INT64, one, None)])
    message('Entry', [(1, 'key', F.TYPE_STRING, one, None), (2, 'value', F.TYPE_STRING, one, None)])
    message('Model', [(7, 'graph', F.TYPE_MESSAGE, one, 'Graph'), (8, 'opset_import', F.TYPE_MESSAGE, many, 'OpsetId'),
                      (14, 'metadata_props', F.TYPE_MESSAGE, many, 'Entry')])
    pool = descriptor_pool.DescriptorPool()
    pool.Add(file)
    return {name: message_factory.GetMessageClass(pool.FindMessageTypeByName('gamst_onnx_subset.' + name))
            for name in ('Model', 'Tensor', 'Node', 'Attribute')}


INT64 = 7        # TensorProto.INT64
INT_ATTR, INTS_ATTR = 2, 7     # AttributeProto.INT, INTS


def _scalar_index(tensor):
    """The value of a scalar integer tensor, else None."""
    import struct
    if list(tensor.dims):
        return None
    if tensor.int64_data:
        return int(tensor.int64_data[0])
    if tensor.int32_data:
        return int(tensor.int32_data[0])
    if tensor.raw_data and tensor.data_type == INT64 and len(tensor.raw_data) == 8:
        return struct.unpack('<q', tensor.raw_data)[0]
    if tensor.raw_data and tensor.data_type == 6 and len(tensor.raw_data) == 4:      # INT32
        return struct.unpack('<i', tensor.raw_data)[0]
    return None


def split_rank5_gathers(data, *, cache_key=None):
    """(model bytes, nodes rewritten): ``data`` (an ONNX model's bytes) with every ``Gather`` of a scalar constant
    index on the output of a rank-5 ``Transpose`` replaced by ``Slice`` + ``Squeeze`` (module docstring).
    ``cache_key`` sets the model's ``COREML_CACHE_KEY`` metadata (a model given as bytes has no path to key on;
    ONNX Runtime takes only letters and digits, fewer than 64)."""
    if cache_key is not None and (not str(cache_key).isascii() or not str(cache_key).isalnum() or len(str(cache_key)) >= 64):
        raise ValueError('a CoreML cache key is letters and digits only, fewer than 64')
    classes = _classes()
    model = classes['Model']()
    model.ParseFromString(data)
    opset = next((item.version for item in model.opset_import if item.domain in ('', 'ai.onnx')), None)
    graph = model.graph
    constants = {item.name: item for item in graph.initializer}
    rank5 = set()
    for node in graph.node:
        if node.op_type == 'Constant' and not node.domain:
            value = next((item.t for item in node.attribute if item.name == 'value' and item.HasField('t')), None)
            if value is not None and node.output:
                constants[node.output[0]] = value
        if node.op_type == 'Transpose' and not node.domain:
            perm = next((list(item.ints) for item in node.attribute if item.name == 'perm'), None)
            if perm is not None and len(perm) == 5 and node.output:
                rank5.add(node.output[0])
    nodes, rewritten = [], 0
    for node in graph.node:
        index = None
        if node.op_type == 'Gather' and not node.domain and len(node.input) == 2 and node.input[0] in rank5 \
                and node.input[1] in constants:
            index = _scalar_index(constants[node.input[1]])
        if index is None or opset is None or opset < 13:
            kept = classes['Node']()
            kept.CopyFrom(node)        # the repeated field is cleared below: keep a copy, not a view
            nodes.append(kept)
            continue
        axis = next((item.i for item in node.attribute if item.name == 'axis'), 0)
        base = (node.name or node.output[0]) + '/coreml_split'
        names = dict(starts=base + '/starts', ends=base + '/ends', axes=base + '/axes', sliced=base + '/sliced')
        stop = index + 1 if index != -1 else 2 ** 63 - 1
        for key, value in (('starts', index), ('ends', stop), ('axes', axis)):
            graph.initializer.add(name=names[key], data_type=INT64, dims=[1], int64_data=[value])
        sliced = classes['Node'](op_type='Slice', name=base + '/Slice',
                                 input=[node.input[0], names['starts'], names['ends'], names['axes']],
                                 output=[names['sliced']])
        squeezed = classes['Node'](op_type='Squeeze', name=base + '/Squeeze', input=[names['sliced'], names['axes']],
                                   output=list(node.output))
        nodes += [sliced, squeezed]
        rewritten += 1
    if rewritten:
        del graph.node[:]
        graph.node.extend(nodes)
    if cache_key is not None:
        for entry in list(model.metadata_props):
            if entry.key == COREML_CACHE_KEY:
                model.metadata_props.remove(entry)
        model.metadata_props.add(key=COREML_CACHE_KEY, value=str(cache_key))
    return model.SerializeToString(), rewritten
