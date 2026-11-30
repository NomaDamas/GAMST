"""Where the identity models (SCRFD, LVFace, PersonViT) run: chosen for the host (CoreML on Apple silicon, CUDA with an
NVIDIA GPU, else the CPU), overridden by ``--set person_binding.device=...`` or the profile, and said in get_pipeline's
notes, the report and the HUD; the exact graph rewrite that lets CoreML take a whole vision transformer; the CoreML
session's cache folder. No model runs (docs/measurements/identity-coreml-2026-11-30.md measured the real ones)."""
import asyncio
import sys
import tempfile
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from gamst.crew.setup import onnx_device
from gamst.providers import onnx_rewrite, person_match
from gamst.recipes import perception_parts as parts

MAC = dict(os='darwin', arch='arm64', accelerator='mps', tier='apple-mps')
CUDA = dict(os='linux', arch='x86_64', accelerator='cuda', tier='cuda-ge24gb')
LINUX_CPU = dict(os='linux', arch='x86_64', accelerator='cpu', tier='cpu-only')
WINDOWS = dict(os='windows', arch='amd64', accelerator='cpu', tier='cpu-only')
FACE = dict(path='/m/lvface.onnx', sha256='9' * 64, detector_path='/m/det.onnx', detector_sha256='5' * 64)


class HostChoice(unittest.TestCase):
    def test_apple_silicon_coreml_gpu_cuda_with_nvidia_else_cpu(self):
        self.assertEqual(onnx_device(MAC), dict(device='coreml', compute_units='CPUAndGPU', host='Apple silicon'))
        self.assertEqual(onnx_device(CUDA)['device'], 'cuda')
        self.assertIsNone(onnx_device(CUDA)['compute_units'])
        for host in (LINUX_CPU, WINDOWS, dict(os='darwin', arch='x86_64', accelerator='cpu')):
            self.assertEqual(onnx_device(host)['device'], 'cpu', host)

    def test_an_override_wins_then_the_profile_then_the_host(self):
        mac = dict(onnx_device=onnx_device(MAC))
        config, chosen = parts.identity_device(FACE, {}, mac)
        self.assertEqual((config['device'], config['compute_units'], chosen), ('coreml', 'CPUAndGPU', 'auto: Apple silicon'))
        self.assertNotIn('device', FACE)                    # the role's config is not changed in place
        config, chosen = parts.identity_device(FACE, dict(device='cpu'), mac)
        self.assertEqual((config['device'], chosen), ('cpu', 'set'))
        self.assertNotIn('compute_units', config)
        config, chosen = parts.identity_device(FACE, dict(device='coreml', compute_units='ALL'), mac)
        self.assertEqual((config['device'], config['compute_units'], chosen), ('coreml', 'ALL', 'set'))
        config, chosen = parts.identity_device(FACE, dict(compute_units='ALL'), mac)
        self.assertEqual((config['device'], config['compute_units'], chosen), ('coreml', 'ALL', 'set'))
        config, chosen = parts.identity_device(dict(FACE, device='cpu'), {}, mac)
        self.assertEqual((config['device'], chosen), ('cpu', 'profile'))
        config, chosen = parts.identity_device(FACE, {}, dict(onnx_device=onnx_device(CUDA)))
        self.assertEqual((config['device'], chosen), ('cuda', 'auto: NVIDIA GPU'))
        self.assertNotIn('compute_units', config)
        self.assertEqual(parts.identity_device(FACE, {}, dict(onnx_device=onnx_device(LINUX_CPU)))[0]['device'], 'cpu')


class Plan(unittest.TestCase):
    def test_the_setup_plan_says_where_the_identity_models_will_run(self):
        from gamst.crew.setup import make_plan
        base = dict(python='3.11.13', ram_bytes=32 << 30, vram_bytes=0, disk_free_bytes=100 << 30)
        roles = {'vision.face_identity': 'lvface.b', 'vision.body_identity': 'personvit.vitb_msmt17'}
        for host, device in ((MAC, 'coreml'), (dict(CUDA, vram_bytes=24 << 30), 'cuda'), (LINUX_CPU, 'cpu')):
            plan = make_plan(roles=roles, dependencies=False, hardware=dict(base, **host))
            for role in roles:
                self.assertEqual(plan['roles'][role]['runs_on']['device'], device, (host, role))
                self.assertNotIn('device', plan['roles'][role]['config'])     # chosen again by the run on its host


class Opening(unittest.TestCase):
    def open_with(self, options, context, refuse=()):
        opened = []

        async def fake_open(client, entry):
            config = entry[0]
            if config.get('device', 'cpu') in refuse:
                raise RuntimeError(f"{config['device']}: the execution provider is not available\nmore")
            opened.append(dict(config))
            return SimpleNamespace(config=config)
        with mock.patch.object(parts, '_open', fake_open):
            worker = asyncio.run(parts._identity_embedder('vision.face_identity', (dict(FACE), 'py', 'face.embedding'),
                                                          options, context))
        return worker, opened

    def test_the_chosen_device_is_recorded_for_get_pipeline_the_report_and_the_hud(self):
        context = dict(onnx_device=onnx_device(MAC))
        worker, opened = self.open_with({}, context)
        self.assertEqual(opened[0]['device'], 'coreml')
        self.assertEqual(context['devices']['vision.face_identity'],
                         dict(device='coreml', compute_units='CPUAndGPU', chosen='auto: Apple silicon'))

    def test_a_host_choice_that_does_not_start_falls_back_to_the_cpu_and_says_so(self):
        context = dict(onnx_device=onnx_device(CUDA))
        worker, opened = self.open_with({}, context, refuse=('cuda',))
        self.assertEqual(worker.config['device'], 'cpu')
        chosen = context['devices']['vision.face_identity']['chosen']
        self.assertTrue(chosen.startswith('auto: NVIDIA GPU; cuda did not start'), chosen)
        self.assertTrue(chosen.endswith(': cpu'), chosen)
        self.assertEqual(context['devices']['vision.face_identity']['device'], 'cpu')

    def test_a_device_the_owner_named_is_never_replaced(self):
        with self.assertRaisesRegex(RuntimeError, 'not available'):
            self.open_with(dict(device='cuda'), dict(onnx_device=onnx_device(MAC)), refuse=('cuda',))
        with self.assertRaises(RuntimeError):
            self.open_with({}, dict(onnx_device=onnx_device(MAC)), refuse=('coreml', 'cpu'))


def protobuf():
    try:
        import google.protobuf  # noqa: F401  (ONNX Runtime's own dependency)
        return True
    except ImportError:
        return False


@unittest.skipUnless(protobuf(), 'protobuf is needed (it comes with ONNX Runtime)')
class Rewrite(unittest.TestCase):
    """Gather(scalar index) on a rank-5 Transpose -> Slice + Squeeze; nothing else changes."""

    def model(self, *, opset=17, perm=(2, 0, 3, 1, 4), constant_node=False):
        c = onnx_rewrite._classes()
        model = c['Model']()
        model.opset_import.add(domain='', version=opset)
        graph = model.graph
        graph.initializer.add(name='w', data_type=1, dims=[3], raw_data=b'\x00' * 12)
        graph.node.add(op_type='Transpose', name='t', input=['x'], output=['qkv']).attribute.add(
            name='perm', type=onnx_rewrite.INTS_ATTR, ints=list(perm))
        for index in range(3):
            source = f'i{index}'
            if constant_node:
                node = graph.node.add(op_type='Constant', output=[source])
                node.attribute.add(name='value', type=4).t.CopyFrom(c['Tensor'](data_type=7, int64_data=[index]))
            else:
                graph.initializer.add(name=source, data_type=7, raw_data=index.to_bytes(8, 'little'))
            graph.node.add(op_type='Gather', name=f'g{index}', input=['qkv', source], output=[f'out{index}']).attribute.add(
                name='axis', type=onnx_rewrite.INT_ATTR, i=0)
        graph.node.add(op_type='Gather', name='shape_gather', input=['shape', 'i0'], output=['s0'])   # not rank 5
        # field 2 (producer_name) is not in the rewrite's schema: it must come back unchanged
        name = b'gamst-test-unknown-field'
        return b'\x12' + bytes([len(name)]) + name + model.SerializeToString()

    def parse(self, data):
        model = onnx_rewrite._classes()['Model']()
        model.ParseFromString(data)
        return model

    def test_each_rank5_scalar_gather_becomes_slice_and_squeeze(self):
        for constant_node in (False, True):
            data, count = onnx_rewrite.split_rank5_gathers(self.model(constant_node=constant_node), cache_key='k1')
            self.assertEqual(count, 3)
            model = self.parse(data)
            ops = [node.op_type for node in model.graph.node if node.op_type != 'Constant']
            self.assertEqual(ops, ['Transpose', 'Slice', 'Squeeze', 'Slice', 'Squeeze', 'Slice', 'Squeeze', 'Gather'])
            slices = [node for node in model.graph.node if node.op_type == 'Slice']
            values = {item.name: list(item.int64_data) for item in model.graph.initializer}
            self.assertEqual([(values[node.input[1]], values[node.input[2]], values[node.input[3]]) for node in slices],
                             [([0], [1], [0]), ([1], [2], [0]), ([2], [3], [0])])
            squeezes = [node for node in model.graph.node if node.op_type == 'Squeeze']
            self.assertEqual([list(node.output) for node in squeezes], [['out0'], ['out1'], ['out2']])
            self.assertIn(b'gamst-test-unknown-field', data)        # a field outside the schema is kept
            self.assertEqual([(item.key, item.value) for item in model.metadata_props], [('COREML_CACHE_KEY', 'k1')])
            self.assertTrue(any(item.name == 'w' and len(item.raw_data) == 12 for item in model.graph.initializer))

    def test_other_gathers_and_old_opsets_are_left_alone(self):
        for model in (self.model(perm=(0, 2, 1, 3)), self.model(opset=11)):
            data, count = onnx_rewrite.split_rank5_gathers(model)
            self.assertEqual(count, 0)
            self.assertEqual([node.op_type for node in self.parse(data).graph.node].count('Gather'), 4)


@unittest.skipUnless(protobuf(), 'protobuf is needed (it comes with ONNX Runtime)')
class CoreMLSession(unittest.TestCase):
    def test_coreml_gets_the_rewritten_graph_and_one_cache_folder_per_model_unit_and_size(self):
        made, disabled = [], []

        class Session:
            def __init__(self, source, options=None, providers=None, disabled_optimizers=None):
                made.append((source, providers))
                disabled.append(disabled_optimizers)

            def get_inputs(self):
                return [SimpleNamespace(shape=['batch', 3, 112, 112])]

        class Options:
            def add_free_dimension_override_by_name(self, name, size):
                made.append(('free', name, size))
        fake = types.ModuleType('onnxruntime')
        fake.InferenceSession, fake.SessionOptions = Session, Options
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(sys.modules, onnxruntime=fake):
            weights = Path(folder) / 'm.onnx'
            weights.write_bytes(Rewrite().model())
            person_match.onnx_session(weights, device='coreml', cache_dir=Path(folder) / 'cache', sha256='ab' * 32)
            source, providers = made[-1]
            self.assertIsInstance(source, bytes)
            self.assertIn(b'gamst' + b'ab' * 16 + b'nofuse', source)
            name, options = providers[0]
            self.assertEqual((name, options['MLComputeUnits'], options['ModelFormat']),
                             ('CoreMLExecutionProvider', 'CPUAndGPU', 'MLProgram'))
            self.assertEqual(Path(options['ModelCacheDirectory']).name, 'abababababababab-CPUAndGPU-nofuse-1')
            self.assertEqual(providers[-1], 'CPUExecutionProvider')
            self.assertIn(('free', 'batch', 1), made)
            self.assertEqual(disabled[-1], ['MatMulAddFusion'])
            made.clear()
            person_match.onnx_session(weights, device='cpu')
            self.assertEqual(made[-1], (str(weights), ['CPUExecutionProvider']))
            with self.assertRaises(ValueError):
                person_match.onnx_session(weights, device='coreml', compute_units='GPU', sha256='ab' * 32)


class Shown(unittest.TestCase):
    def test_the_hud_says_where_each_model_runs(self):
        try:
            import cv2  # noqa: F401
            import numpy  # noqa: F401
        except ImportError:
            self.skipTest('opencv is needed')
        from gamst.views import CountView
        devices = {'vision.pose': dict(device='coreml', compute_units='CPUAndGPU', chosen='profile'),
                   'vision.face_identity': dict(device='coreml', compute_units='CPUAndGPU', chosen='auto: Apple silicon'),
                   'vision.body_identity': dict(device='cpu', chosen='set')}
        pipeline = SimpleNamespace(name='x', mode='count', inputs={}, notes=dict(devices=devices),
                                   recipe_context=dict(recipe=dict(modules=[])), modules={},
                                   lost=lambda capability: dict(gaps=0, frames=0), status=lambda: dict(modules={}))
        view = CountView(pipeline, capabilities=())
        text = ' '.join(line for line, _ in view._notes())
        say = view._say
        self.assertIn(say('얼굴 coreml/CPUAndGPU (자동)', 'face coreml/CPUAndGPU (auto)'), text)
        self.assertIn(say('몸 cpu (지정)', 'body cpu (set)'), text)
        self.assertIn(say('자세 coreml/CPUAndGPU', 'pose coreml/CPUAndGPU'), text)


if __name__ == '__main__':
    unittest.main()
