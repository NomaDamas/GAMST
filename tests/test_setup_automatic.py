"""Setup does the whole preparation: files inside zips, checkpoints converted to ONNX, a Python for worker environments."""
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from gamst import recipes
from gamst.crew import registry, setup
from gamst.crew.registry import ROLES

MAC = dict(tier='apple-mps', accelerator='mps', os='darwin', arch='arm64', python='3.10.11', ram_bytes=32 << 30,
           vram_bytes=0, disk_free_bytes=1 << 40)
LINUX = dict(MAC, tier='cpu-only', accelerator='cpu', os='linux', arch='x86_64')


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Directory(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.tmp = Path(holder.name)


class Zips(Directory):
    def weight(self, files, member='end2end.onnx', digest=None):
        data = io.BytesIO()
        with zipfile.ZipFile(data, 'w') as packed:
            for name, content in files.items():
                packed.writestr(name, content)
        source = self.tmp / f'source-{len(list(self.tmp.iterdir()))}.zip'
        source.write_bytes(data.getvalue())
        return dict(name='pose.onnx', url=source.as_uri(), sha256=digest or sha(b'model'), size_bytes=5, member=member)

    def test_the_member_is_unpacked_verified_and_the_zip_removed(self):
        target = self.tmp / 'models' / 'pose.onnx'
        weight = self.weight({'2023/rtmw/end2end.onnx': b'model', '2023/rtmw/other.txt': b'x', '../end.onnx': b'evil'})
        result = setup.download_weight(weight, target)
        self.assertEqual((target.read_bytes(), result['cached'], result['bytes']), (b'model', False, 5))
        self.assertEqual([path.name for path in target.parent.iterdir()], ['pose.onnx'])
        self.assertTrue(setup.download_weight(weight, target)['cached'])

    def test_a_wrong_digest_a_missing_member_and_a_web_page_are_refused(self):
        target = self.tmp / 'models' / 'pose.onnx'
        page = self.tmp / 'page.html'
        page.write_text('<html>quota</html>')
        for weight, message in ((self.weight({'a/end2end.onnx': b'other'}), 'sha256 mismatch'),
                                (self.weight({'a/b.onnx': b'model'}), 'expected one end2end.onnx'),
                                (self.weight({'a/end2end.onnx': b'model', 'b/end2end.onnx': b'model'}), 'found 2'),
                                (dict(self.weight({}), url=page.as_uri()), 'not a zip')):
            with self.assertRaisesRegex(setup.SetupError, message):
                setup.download_weight(weight, target)
            self.assertEqual(list(target.parent.iterdir()), [])


class Certificates(unittest.TestCase):
    def test_pips_certificates_are_used_when_certifi_is_not_installed(self):
        """A fresh venv of python.org's macOS Python: no certifi, and no certificates of its own."""
        with patch.dict('sys.modules', {'certifi': None}), \
                patch.object(setup.ssl, 'create_default_context') as context:
            setup._tls()
        self.assertIn('pip', context.call_args.kwargs['cafile'])


class Exports(Directory):
    def export(self, difference=1e-5, files=None):
        chosen = registry.candidate('vision.body_identity', 'personvit.vitb_msmt17')
        weights = [weight.as_dict() for weight in chosen.weights]

        def run(args, **_):
            self.commands.append([str(arg) for arg in args])
            if any(str(arg).endswith('personvit_export.py') for arg in args):
                Path(args[-1]).write_bytes(b'onnx')
                return unittest.mock.Mock(stdout='note\n' + json.dumps(dict(max_abs_diff=difference)) + '\n')
            return unittest.mock.Mock(stdout='')

        def fetch(weight, path):
            path.write_bytes(b'x')
            self.fetched.append(weight['name'])
            return dict(name=weight['name'], path=str(path))
        self.commands, self.fetched = [], []
        with patch.object(setup, '_run', run), patch.object(setup, 'download_weight', fetch):
            return setup._exported(chosen, weights, self.tmp / 'models', self.tmp / 'prefix')

    def test_only_the_converted_model_stays_and_is_not_converted_twice(self):
        first = self.export()
        self.assertEqual(self.fetched, ['transformer_120.pth', 'vit_pytorch.py'])
        script = next(command for command in self.commands if any('personvit_export' in arg for arg in command))
        self.assertEqual(script[1], '-I')
        self.assertEqual([Path(arg).name for arg in script[3:]], ['vit_pytorch.py', 'transformer_120.pth', 'personvit_vitb_msmt17.onnx'])
        self.assertEqual(sorted(path.name for path in (self.tmp / 'models').iterdir()),
                         ['personvit_vitb_msmt17.onnx', 'personvit_vitb_msmt17.onnx.export.json'])
        self.assertEqual(list((self.tmp / 'prefix').iterdir()), [])        # the torch environment and checkpoint are gone
        second = self.export()
        self.assertEqual((self.fetched, self.commands, second['cached']), ([], [], True))
        self.assertEqual((first['sha256'], second['sha256']), (sha(b'onnx'), sha(b'onnx')))
        (self.tmp / 'models' / 'personvit_vitb_msmt17.onnx').write_bytes(b'changed')
        with self.assertRaisesRegex(setup.SetupError, 'not the file setup converted'):
            self.export()

    def test_a_conversion_that_differs_from_pytorch_is_refused(self):
        for difference in (0.5, None, float('nan')):
            with self.assertRaisesRegex(setup.SetupError, 'differs from PyTorch'):
                self.export(difference)
            self.assertEqual(list((self.tmp / 'models').iterdir()), [])


class Interpreters(Directory):
    def found(self, running, path=()):
        commands = []

        def run(args, **options):
            commands.append(([str(arg) for arg in args], options.get('env') or {}))
            return unittest.mock.Mock(stdout='/managed/python3.11\n')
        with patch.object(setup.platform, 'python_version', return_value=running), patch.object(setup, '_run', run), \
                patch.object(setup.shutil, 'which', lambda name: dict(path).get(name)):
            return setup._base_python('3.11', self.tmp), commands

    def test_this_one_then_the_path_then_a_managed_python(self):
        self.assertEqual(self.found('3.12.1'), (setup.sys.executable, []))
        self.assertEqual(self.found('3.10.1', {'python3.12': '/p312'}), ('/p312', []))
        self.assertEqual(self.found('3.14.0', {'python3.13': '/p313'}), ('/p313', []))    # no wheels for 3.14 yet
        python, commands = self.found('3.10.1', {'uv': '/uv'})
        self.assertEqual((python, commands[0][0]), ('/managed/python3.11', ['/uv', 'python', 'install', '3.11']))
        self.assertEqual(commands[0][1]['UV_PYTHON_INSTALL_DIR'], str(self.tmp / 'pythons'))
        _, commands = self.found('3.10.1')
        self.assertEqual(commands[0][0][1:3], ['-m', 'venv'])                             # no uv either: its own copy
        self.assertIn(setup.UV, commands[1][0])


class MediaTools(Directory):
    def test_ffmpeg_is_downloaded_only_when_the_machine_has_none(self):
        from gamst import media_tools
        fetched = []

        def fetch(weight, path):
            self.assertRegex(weight['sha256'], '^[0-9a-f]{64}$')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'#!')
            fetched.append(weight['url'].rsplit('/', 1)[-1])
        with patch.dict('os.environ', GAMST_TOOLS=str(self.tmp / 'tools')), patch.object(setup, 'download_weight', fetch), \
                patch.object(media_tools.platform, 'system', return_value='Linux'), \
                patch.object(media_tools.platform, 'machine', return_value='aarch64'):
            with patch.object(media_tools.shutil, 'which', lambda name: '/usr/bin/' + name):
                self.assertEqual(media_tools.install(), dict(ffmpeg='/usr/bin/ffmpeg', ffprobe='/usr/bin/ffprobe'))
                self.assertEqual(fetched, [])
            with patch.object(media_tools.shutil, 'which', return_value=None):
                self.assertIsNone(media_tools.find('ffprobe'))
                found = media_tools.install()
                self.assertEqual(fetched, ['ffmpeg-linux-arm64', 'ffprobe-linux-arm64'])
                self.assertEqual(found['ffprobe'], media_tools.find('ffprobe'))
                media_tools.install()
                self.assertEqual(len(fetched), 2)


class Recipes(unittest.TestCase):
    def test_every_recipe_and_stack_is_set_up_without_manual_steps(self):
        for name in sorted(path.stem for path in Path(recipes.__file__).parent.glob('*.json')):
            raw = json.loads((Path(recipes.__file__).parent / f'{name}.json').read_text(encoding='utf-8'))
            for stack in [None, *recipes.stack_names(raw)]:
                for timing in ((None, 'realtime', 'post') if stack else (None,)):
                    for host in (MAC, LINUX):
                        with self.subTest(recipe=name, stack=stack, timing=timing, os=host['os']):
                            steps = recipes.plan(recipes.load(name, stack=stack, timing=timing), hardware=host)
                            for role, selection in steps['roles'].items():
                                chosen = ROLES[role].candidates[selection['model']]
                                self.assertTrue(chosen.automatic, f"{role} {selection['model']}")
                                self.assertTrue(all(weight.url and weight.sha256 for weight in chosen.weights), selection['model'])
                            running = steps['hardware']['python']
                            with patch.object(setup.platform, 'python_version', return_value=running):
                                setup._validate_plan(recipes.plan(recipes.load(name, stack=stack, timing=timing), hardware=host))

    def test_the_written_settings_are_what_the_workers_accept(self):
        from gamst.providers.rtmw_pose import check_config
        files = [dict(name='end2end.onnx', path='/m/end2end.onnx', sha256='a' * 64),
                 dict(name='yolox_m_humanart.onnx', path='/m/yolox_m_humanart.onnx', sha256='b' * 64)]
        for host, device in ((MAC, 'coreml'), (LINUX, 'auto')):
            selection = setup.make_plan(roles={'vision.pose': 'rtmw.l_384x288'}, dependencies=False,
                                        hardware=host)['roles']['vision.pose']
            config = setup._role_config(selection, files, None)
            check_config(config)
            self.assertEqual((config['device'], config['path'], config['det_path']),
                             (device, '/m/end2end.onnx', '/m/yolox_m_humanart.onnx'))
        for role, model in (('vision.body_identity', 'personvit.vitb_msmt17'), ('vision.ball', 'tracknetv3.shuttlecock')):
            selection = setup.make_plan(roles={role: model}, dependencies=False, hardware=MAC)['roles'][role]
            config = setup._role_config(selection, files[:1], None)
            self.assertEqual((config['path'], config['sha256']), ('/m/end2end.onnx', 'a' * 64))

    def test_licence_bound_models_stay_manual_and_non_commercial_ones_say_so(self):
        self.assertFalse(ROLES['vision.pose'].candidates['sapiens2.1b'].automatic)
        warnings = setup.make_plan(roles={'vision.body_identity': 'personvit.vitb_msmt17'}, dependencies=False, hardware=MAC)['warnings']
        self.assertTrue(any('non-commercial use only' in line for line in warnings))


if __name__ == '__main__':
    unittest.main()
