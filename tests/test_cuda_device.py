"""``device='cuda'`` for the ONNX models (RTMW + YOLOX, SCRFD, LVFace, PersonViT): accepted by the settings check, and
refused when ONNX Runtime falls back to the CPU (it does so silently, and a CPU run must never be reported as CUDA)."""
import sys
import types
import unittest
from unittest import mock

from gamst.providers import person_match, rtmw_pose

PINNED = dict(path='m.onnx', sha256='0' * 64, det_path='d.onnx', det_sha256='0' * 64)


def fake_ort(providers_taken):
    module = types.ModuleType('onnxruntime')
    module.__version__ = 'test'
    module.get_available_providers = lambda: list(providers_taken)

    class Session:
        def __init__(self, path, options=None, providers=None):
            self.asked = providers

        def get_providers(self):
            return list(providers_taken)
    module.InferenceSession = Session
    return module


class CudaDevice(unittest.TestCase):
    def test_settings_accept_cuda_and_still_refuse_unknown(self):
        rtmw_pose.check_config(dict(PINNED, device='cuda'))
        with self.assertRaises(ValueError):
            rtmw_pose.check_config(dict(PINNED, device='mps'))
        with mock.patch.dict(sys.modules, onnxruntime=fake_ort(['CPUExecutionProvider'])), \
                self.assertRaises(ValueError):
            person_match.onnx_session('m.onnx', device='mps')

    def test_cuda_session_refuses_a_cpu_fallback(self):
        with mock.patch.dict(sys.modules, onnxruntime=fake_ort(['CPUExecutionProvider'])):
            with self.assertRaisesRegex(RuntimeError, 'CUDA execution provider is not available'):
                rtmw_pose.cuda_session('m.onnx')

    def test_cuda_session_asks_for_cuda_first(self):
        with mock.patch.dict(sys.modules, onnxruntime=fake_ort(['CUDAExecutionProvider', 'CPUExecutionProvider'])):
            session = rtmw_pose.cuda_session('m.onnx')
        self.assertEqual(session.asked[0][0], 'CUDAExecutionProvider')
        self.assertEqual(session.asked[-1], 'CPUExecutionProvider')


if __name__ == '__main__':
    unittest.main()
