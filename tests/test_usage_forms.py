"""Usage forms a mod can reference the game through, plus the example config. Run: python -m unittest discover -s tests"""

import importlib.util
import json
import os
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('game_update_watch', ROOT / 'src/game_update_watch.py')
watch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watch)
CONFIG = json.loads((ROOT / 'examples/game-update-watch.json').read_text(encoding='utf-8'))
watch.configure(CONFIG)

HUD_PATH = 'ScheduleOne-stripped/UI/HUD.cs'
HUD_BEFORE = '''namespace ScheduleOne.UI;
public class HUD : MonoBehaviour
{
    public static HUD Instance;
    public void ShowPopup(string text);
    public static void Hide();
    public void Save(string folder);
}
'''
HUD_AFTER = (HUD_BEFORE
             .replace('public void ShowPopup(string text);', 'public void ShowPopup(string text, float time);')
             .replace('    public static void Hide();\n', '')
             .replace('public void Save(string folder);',
                      'public void Save(string folder);\n    public void Save(bool quick);'))


def report_for(files, before=HUD_BEFORE, after=HUD_AFTER):
    """Run the real analysis of one HUD.cs change against the given mod files."""
    index = watch.ModIndex(files, CONFIG['game_namespace'], CONFIG.get('il2cpp_prefix', 'Il2Cpp'),
                           CONFIG.get('by_name_reflection_calls', ()))
    sides = {'old': before, 'new': after}
    analysis = watch.analyze(CONFIG, index, [('M', HUD_PATH)],
                             lambda side, path: sides[side] if path == HUD_PATH else None)
    return analysis.reports[0] if analysis.reports else None


def findings(report):
    return {finding.change.name: {use.kind for use in finding.uses} for finding in report.findings}


class UsageFormTests(unittest.TestCase):
    def test_type_alias_with_either_runtime_prefix(self):
        for target in ('ScheduleOne.UI.HUD', 'Il2CppScheduleOne.UI.HUD'):
            report = report_for({'Mod/Popup.cs': f'''using GameHud = {target};
class Popup {{ void M() {{ GameHud.Hide(); }} }}
'''})
            self.assertEqual('breaking', report.severity, target)

    def test_import_and_direct_member_access(self):
        report = report_for({'Mod/Popup.cs': '''using Il2CppScheduleOne.UI;
class Popup { void M() { HUD.Hide(); } }
'''})
        self.assertEqual('breaking', report.severity)

    def test_global_using_alias_applies_to_every_file(self):
        report = report_for({
            'Mod/GlobalUsings.cs': 'global using ScheduleOne = Il2CppScheduleOne;\n',
            'Mod/Popup.cs': 'class Popup { void M() { ScheduleOne.UI.HUD.Hide(); } }\n',
        })
        self.assertEqual('breaking', report.severity)
        self.assertIn('direct', findings(report)['Hide'])

    def test_global_using_import_applies_to_every_file(self):
        report = report_for({
            'Mod/GlobalUsings.cs': 'global using ScheduleOne.UI;\n',
            'Mod/Popup.cs': 'class Popup { void M() { HUD.Hide(); } }\n',
        })
        self.assertEqual('breaking', report.severity)
        self.assertIsNone(report_for({
            'Mod/GlobalUsings.cs': 'global using ScheduleOne.UI;\n',
            'Mod/Other.cs': 'class Other { void M() { } }\n',
        }))

    def test_using_static_members_count_as_direct(self):
        report = report_for({'Mod/Popup.cs': '''#if MONO
using static ScheduleOne.UI.HUD;
#else
using static Il2CppScheduleOne.UI.HUD;
#endif
class Popup { void M() { Hide(); } }
'''})
        self.assertEqual('breaking', report.severity)
        self.assertIn('direct', findings(report)['Hide'])

    def test_name_only_harmony_patch_breaks_on_a_new_overload(self):
        patch = '''using HarmonyLib;
[HarmonyPatch(typeof(Il2CppScheduleOne.UI.HUD), "Save")]
static class SavePatch { static void Postfix() { } }
'''
        self.assertEqual('breaking', report_for({'Mod/SavePatch.cs': patch},
                                                after=HUD_BEFORE.replace(
                                                    'public void Save(string folder);',
                                                    'public void Save(string folder);\n'
                                                    '    public void Save(bool quick);')).severity)
        typed = patch.replace('"Save")]', '"Save", new Type[] { typeof(string) })]')
        self.assertEqual('review', report_for({'Mod/SavePatch.cs': typed},
                                              after=HUD_BEFORE.replace(
                                                  'public void Save(string folder);',
                                                  'public void Save(string folder);\n'
                                                  '    public void Save(bool quick);')).severity)

    def test_typed_reflection_lookup(self):
        report = report_for({'Mod/Reflect.cs': '''using HarmonyLib;
class Reflect { object M() => AccessTools.Method(typeof(ScheduleOne.UI.HUD), "Hide"); }
'''})
        self.assertIn('reflection', findings(report)['Hide'])

    def test_unrelated_mod_is_not_reported(self):
        self.assertIsNone(report_for({'Mod/Other.cs': 'class Other { void Hide() { } }\n'}))


class ConfigTests(unittest.TestCase):
    def test_config_names_this_project(self):
        self.assertEqual(CONFIG['project'], watch.PROJECT)
        self.assertEqual(CONFIG['marker_prefix'], watch.MARKER_PREFIX)
        for key in ('repository', 'archive_root', 'game_namespace', 'branches', 'mod_sources'):
            self.assertIn(key, CONFIG)
        for name, branch in CONFIG['branches'].items():
            self.assertRegex(branch['baseline'], r'^[0-9a-f]{40}$', name)

    def test_config_must_name_its_project_and_markers(self):
        # Without an explicit marker prefix the watcher could not find its existing issues.
        for key in ('project', 'marker_prefix'):
            with self.assertRaises(SystemExit):
                watch.configure({k: v for k, v in CONFIG.items() if k != key})
        self.assertEqual(CONFIG['marker_prefix'], watch.MARKER_PREFIX)

    def test_root_and_config_come_from_the_environment(self):
        with tempfile.TemporaryDirectory() as root,                 patch.dict(os.environ, {'WATCH_ROOT': root, 'WATCH_CONFIG': 'ci/watch.json'}):
            fresh = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(fresh)
            self.assertEqual(Path(root).resolve(), fresh.ROOT)
            self.assertEqual(Path(root).resolve() / 'ci/watch.json', fresh.CONFIG_PATH)

    def test_local_sources_must_contain_code(self):
        with tempfile.TemporaryDirectory() as root,                 patch.dict(os.environ, {'GITHUB_SHA': 'f' * 40}),                 patch.object(watch, 'ROOT', Path(root)):
            with self.assertRaises(SystemExit):
                watch.ModSources(CONFIG, 'owner/mod', None).index('')
            (Path(root) / 'Mod').mkdir()
            (Path(root) / 'Mod/Popup.cs').write_text('class Popup { }' + chr(10), encoding='utf-8')
            self.assertEqual(['Mod/Popup.cs'],
                             [f.path for f in watch.ModSources(CONFIG, 'owner/mod', None).index('').files])


if __name__ == '__main__':
    unittest.main()
