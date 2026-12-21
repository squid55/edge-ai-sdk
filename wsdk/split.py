"""Split a YOLO raw head into two outputs: boxes (1, 4, N) and class scores (1, nc, N).

An Ultralytics export ends in one Concat that joins box coordinates (0..input size) with scores (0..1).
Camera converters quantise each output tensor with one scale, so that joined tensor loses the scores.
The vendors' own converted models stop one step earlier, with two outputs. This does the same to an ONNX
file, changing nothing else: the Concat is removed and its two inputs become the graph outputs.
"""
import onnx
from onnx import shape_inference


def split_head(onnx_bytes):
    """Return (new_onnx_bytes, {'boxes': name, 'scores': name}), or (None, reason) when the model does not end that way."""
    model = onnx.load_from_string(onnx_bytes)
    g = model.graph
    if len(g.output) != 1:
        return None, f'the model has {len(g.output)} outputs, not one joined head'
    out = g.output[0].name
    node = next((n for n in g.node if out in n.output), None)
    if node is None or node.op_type != 'Concat' or len(node.input) != 2:
        return None, f'the last operation is {node.op_type if node else "missing"}, not a Concat of boxes and scores'
    axis = next((a.i for a in node.attribute if a.name == 'axis'), None)
    if axis != 1:
        return None, f'the last Concat joins along axis {axis}, not the channel axis'
    shapes = {v.name: [d.dim_value for d in v.type.tensor_type.shape.dim]
              for v in shape_inference.infer_shapes(model).graph.value_info}
    a, b = node.input
    sa, sb = shapes.get(a), shapes.get(b)
    if not sa or not sb or len(sa) != 3 or len(sb) != 3:
        return None, 'cannot read the shapes of the two parts of the head'
    if sa[1] == 4 and sb[1] != 4: boxes, scores = a, b
    elif sb[1] == 4 and sa[1] != 4: boxes, scores = b, a
    elif sa[1] == 4 and sb[1] == 4: boxes, scores = a, b        # a 4-class model: an Ultralytics head joins boxes first
    else:
        return None, f'cannot tell boxes from scores (channels {sa[1]} and {sb[1]})'
    g.node.remove(node)
    del g.output[:]
    for name in (boxes, scores):
        g.output.append(onnx.helper.make_tensor_value_info(name, onnx.TensorProto.FLOAT, shapes[name]))
    onnx.checker.check_model(model)
    return model.SerializeToString(), {'boxes': boxes, 'scores': scores}


def join_outputs(outputs):
    """Two outputs (boxes with 4 channels, scores) in any order -> the joined (1, 4+nc, N) layout. One output is returned as it is."""
    import numpy as np
    if len(outputs) != 2:
        return outputs[0]
    a, b = outputs
    if a.shape[1] == 4 and b.shape[1] != 4: return np.concatenate([a, b], 1)
    if b.shape[1] == 4 and a.shape[1] != 4: return np.concatenate([b, a], 1)
    if a.shape[1] == 4 and b.shape[1] == 4: return np.concatenate([a, b], 1)      # 4 classes: boxes come first, as split_head writes them
    raise ValueError(f'two outputs, but cannot tell boxes from scores: shapes {a.shape} and {b.shape}')
