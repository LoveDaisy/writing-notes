"""Regression probes for the series audit; no files are written or sites requested."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import re
import unittest
from unittest.mock import patch

import check_mountains as audit


class PublicationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.baseline = json.loads(audit.BASELINE.read_text())
        cls.articles = [audit.ROOT / rel for rel in cls.baseline['articles']]
        cls.second = cls.articles[1]
        cls.fourth = cls.articles[3]
        cls.text = {p: p.read_text() for p in cls.articles}
        cls.image = audit.ROOT / cls.baseline['images'][0]['path']

    def run_audit(self, texts=None, images=None):
        read_text, read_bytes = Path.read_text, Path.read_bytes
        texts, images = texts or {}, images or {}

        def text(path, *args, **kwargs):
            return texts[path] if path in texts else read_text(path, *args, **kwargs)

        def data(path, *args, **kwargs):
            return images[path] if path in images else read_bytes(path, *args, **kwargs)

        output = io.StringIO()
        with patch.object(Path, 'read_text', text), patch.object(Path, 'read_bytes', data):
            with redirect_stdout(output):
                audit.main()
        return output.getvalue()

    def reject_text(self, path, old, new, message):
        self.assertIn(old, self.text[path])
        with self.assertRaisesRegex(ValueError, message):
            self.run_audit({path: self.text[path].replace(old, new, 1)})

    def test_current_publication(self):
        output = self.run_audit()
        for expected in ('4 manuscript identities', '65 original LFS images',
                         '67 resolved image references', '16 research targets'):
            self.assertIn(expected, output)

    def test_prose_summary_and_date_remain_editable(self):
        modified = self.text[self.second].replace('想自己挪一挪', '想自己动手挪一挪', 1)
        modified = modified.replace('summary: ', 'summary: 我们来看看。', 1)
        modified, count = re.subn(r'^revised: .+$', "revised: '2099-01-01'", modified,
                                  count=1, flags=re.MULTILINE)
        self.assertEqual(count, 1)
        self.assertIn('PASS:', self.run_audit({self.second: modified}))

    def test_unrelated_readme_content_is_outside_scope(self):
        readme = audit.ROOT / 'README.md'
        modified = readme.read_text() + '\n[Unrelated note](missing-note.md)\n'
        self.assertIn('PASS:', self.run_audit({readme: modified}))

    def test_identity_change_is_rejected(self):
        self.reject_text(self.second, 'routeId: mountains-2', 'routeId: another-route',
                         'manuscript identity changed')

    def test_title_change_is_rejected(self):
        self.reject_text(self.second, '# 寻找高山（二）', '# 寻找高山', 'manuscript title changed')

    def test_unclosed_identity_quote_is_rejected(self):
        self.reject_text(self.second, 'routeId: mountains-2', 'routeId: "mountains-2',
                         'unclosed identity field quote')

    def test_image_corruption_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'image bytes changed'):
            self.run_audit(images={self.image: b'broken image'})

    def test_lfs_pointer_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'LFS pointer instead of original image'):
            self.run_audit(images={self.image: b'version https://git-lfs.github.com/spec/v1\n'})

    def test_lfs_attribute_is_required(self):
        with patch.object(audit.subprocess, 'run') as run:
            run.return_value.stdout = ''
            with self.assertRaisesRegex(ValueError, 'must use Git LFS'):
                self.run_audit()

    def test_missing_image_reference_is_rejected(self):
        figure = next(m[0] for m in audit.LINK.finditer(self.text[self.second]) if m[1])
        self.reject_text(self.second, figure + '\n', '',
                         'manuscript figures changed')

    def test_caption_text_change_is_rejected(self):
        self.reject_text(self.second, '箭头指向贡嘎山。', '箭头指向另一座山。',
                         'manuscript figure_details_sha256 changed')

    def test_caption_detachment_is_rejected(self):
        self.reject_text(self.second, '\n*从原来选的地方', '\n\n*从原来选的地方',
                         'detached caption')

    def test_table_caption_change_is_rejected(self):
        self.reject_text(self.fourth, '两张照片都是 David Brossard 拍的',
                         '两张照片都是他拍的', 'manuscript figure_details_sha256 changed')

    def test_research_target_change_is_rejected(self):
        self.reject_text(self.second, '/assets/mechanism_evidence.json)',
                         '/assets/other.json)', 'manuscript links changed')

    def test_removed_scientific_reference_is_rejected(self):
        self.reject_text(self.second,
                         '[Cloud-Capped Towers: Capturing Terrain Characteristics Using Topographic Functionals](https://doi.org/10.1515/quageo-2015-0033)',
                         'Cloud-Capped Towers', 'manuscript links changed')

    def test_removed_repeated_reference_is_rejected(self):
        self.reject_text(self.second, '[上一篇文章](https://wonderloom.space/writing/articles/mountains-1/)',
                         '上一篇文章', 'manuscript links changed')

    def test_reference_author_change_with_same_url_is_rejected(self):
        self.reject_text(self.second, 'Edward Earl、David Metzler，', '另一位作者，',
                         'manuscript references_sha256 changed')

    def test_terrain_credit_removal_with_same_links_is_rejected(self):
        self.reject_text(self.second, 'provided under COPERNICUS by the European Union and ESA; all rights reserved',
                         '', 'manuscript references_sha256 changed')

    def test_closing_text_change_is_rejected(self):
        self.reject_text(self.fourth, '窗框也拍进去吧。', '窗框也拍进去。', 'approved closing differs')

    def test_closing_whitespace_change_is_rejected(self):
        self.reject_text(self.fourth, '窗框也拍进去吧。\n\n\n\n',
                         '窗框也拍进去吧。\n\n', 'approved closing differs')

    def test_readme_series_index_is_required(self):
        readme = audit.ROOT / 'README.md'
        rel = str(self.second.relative_to(audit.ROOT))
        modified = readme.read_text().replace(f']({rel})', '](README.md)', 1)
        with self.assertRaisesRegex(ValueError, 'README index missing'):
            self.run_audit({readme: modified})


class JPEGTests(unittest.TestCase):
    # Minimal SOF0 for width=3, height=2; dimensions do not require decoding a scan.
    FRAME = bytes.fromhex('ff c0 00 0b 08 00 02 00 03 01 01 11 00')

    def test_tem_has_no_segment_length(self):
        data = bytes.fromhex('ff d8 ff 01 ff e0 00 04 61 62') + self.FRAME
        self.assertEqual(audit.dimensions(data), [3, 2])

    def test_fill_and_restart_markers(self):
        data = bytes.fromhex('ff d8 ff ff 01 ff d0') + self.FRAME
        self.assertEqual(audit.dimensions(data), [3, 2])

    def test_incomplete_headers_are_rejected(self):
        for tail in ('ff', 'ff ff', 'ff e0 00', 'ff e0 00 08 61',
                     'ff c0 00 04 08 00', 'ff d9', 'ff da 00 02'):
            with self.subTest(tail=tail), self.assertRaises(ValueError):
                audit.dimensions(bytes.fromhex('ff d8 ' + tail))


if __name__ == '__main__':
    unittest.main()
