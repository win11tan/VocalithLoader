# -*- coding: utf-8 -*-
"""linkage：往 LingChat 角色配置里写权重的那一层。

这层的错最难查——写坏了不会报错，客户端只是出不来该有的声音。
所以每个用例都盯着同一件事：写完读回来，是不是真的对。
"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import linkage  # noqa: E402


FULL = """title: 风雪
voice_models:
  sbv2_name: Fusetsu_v1.5
  gsv_voice_text: ''
  gsv_voice_filename: ''
  gsv_gpt_model_name: ''
  gsv_sovits_model_name: ''
tts_type: sbv2
"""


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = os.path.join(self.tmp, "LingChat")
        self.chars = os.path.join(self.root, "data", "game_data", "characters")
        os.makedirs(self.chars)
        self.gpt = self._file("yukikaze-e12.ckpt")
        self.sovits = self._file("yukikaze_e4_s196.pth")
        self.wav = self._file("ref.wav")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _file(self, name):
        p = os.path.join(self.tmp, name)
        with open(p, "wb") as f:
            f.write(b"x")
        return p

    def role(self, folder, body):
        d = os.path.join(self.chars, folder)
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, "settings.yml")
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(body)
        return p

    def read(self, p):
        with open(p, encoding="utf-8") as f:
            return f.read()

    def bind(self, folder="风雪", text="テスト"):
        return linkage.bind(self.root, folder, self.gpt, self.sovits, self.wav, text)


class BindTest(Base):
    def test_fills_existing_fields(self):
        p = self.role("风雪", FULL)
        r = self.bind()
        self.assertTrue(r["ok"], r.get("msg"))
        info = linkage.read_role(self.root, "风雪")
        self.assertTrue(info["bound"])
        self.assertEqual(info["gpt"], self.gpt)
        self.assertEqual(info["text"], "テスト")
        self.assertEqual(info["tts_type"], "gsv")
        # 别人的字段不能被顺手吃掉
        self.assertIn("sbv2_name: Fusetsu_v1.5", self.read(p))

    def test_adds_voice_models_block_when_missing(self):
        # 没有 voice_models 段时，老代码只改 tts_type 就报「已接入」，
        # 四个字段一个都没落盘，客户端找不到权重还会走 gsv
        p = self.role("新角色", "title: 新角色\ntts_type: sbv2\n\nother:\n  foo: 1\n")
        r = self.bind("新角色")
        self.assertTrue(r["ok"], r.get("msg"))
        info = linkage.read_role(self.root, "新角色")
        self.assertTrue(info["bound"], "补了段就要能读回来四个字段")
        body = self.read(p)
        self.assertIn("voice_models:", body)
        self.assertIn("foo: 1", body, "原有内容不能丢")

    def test_keeps_other_lines_untouched(self):
        body = "# 用户自己写的注释\n" + FULL + "\nmemory: []\n"
        p = self.role("风雪", body)
        self.assertTrue(self.bind()["ok"])
        after = self.read(p)
        self.assertIn("# 用户自己写的注释", after)
        self.assertIn("memory: []", after)

    def test_refuses_when_weight_file_missing(self):
        self.role("风雪", FULL)
        r = linkage.bind(self.root, "风雪", self.gpt, self.sovits,
                         os.path.join(self.tmp, "没有这个.wav"), "x")
        self.assertFalse(r["ok"])
        self.assertIn("参考音频", r["msg"])

    def test_refuses_when_character_missing(self):
        r = self.bind("不存在")
        self.assertFalse(r["ok"])

    def test_refuses_empty_text(self):
        self.role("风雪", FULL)
        r = self.bind(text="   ")
        self.assertFalse(r["ok"])
        self.assertIn("参考文本", r["msg"])

    def test_twice_in_the_same_second_keeps_both_backups(self):
        self.role("风雪", FULL)
        self.assertTrue(self.bind()["ok"])
        self.assertTrue(self.bind()["ok"])
        d = os.path.join(self.chars, "风雪")
        names = [f for f in os.listdir(d) if f.startswith("settings.yml.bak_link_")]
        self.assertEqual(len(names), 2, "同一秒接两次不能互相覆盖备份")


class BackupTest(Base):
    def test_keeps_first_and_a_few_recent(self):
        self.role("风雪", FULL)
        for i in range(9):
            self.assertTrue(self.bind(text="测试%d" % i)["ok"])
        d = os.path.join(self.chars, "风雪")
        names = sorted(f for f in os.listdir(d) if f.startswith("settings.yml.bak_link_"))
        self.assertLessEqual(len(names), 5, "备份不能无限涨")
        self.assertIn("sbv2_name", self.read(os.path.join(d, names[0])),
                      "最早那份是接入前的原始配置，必须留着")

    def test_unbind_restores_the_original(self):
        self.role("风雪", FULL)
        for i in range(3):
            self.assertTrue(self.bind(text="测试%d" % i)["ok"])
        r = linkage.unbind(self.root, "风雪")
        self.assertTrue(r["ok"])
        info = linkage.read_role(self.root, "风雪")
        self.assertFalse(info["bound"], "断开以后不该还带着权重")
        self.assertEqual(info["tts_type"], "sbv2", "要回到最初的 tts 类型")

    def test_unbind_without_backup_clears_fields(self):
        p = self.role("风雪", FULL)
        d = os.path.dirname(p)
        self.assertTrue(self.bind()["ok"])
        for f in os.listdir(d):
            if f.startswith("settings.yml.bak_link_"):
                os.remove(os.path.join(d, f))
        r = linkage.unbind(self.root, "风雪")
        self.assertTrue(r["ok"], r.get("msg"))
        self.assertFalse(linkage.read_role(self.root, "风雪")["bound"])

    def test_unbind_missing_character(self):
        self.assertFalse(linkage.unbind(self.root, "不存在")["ok"])


class ReadRoleTest(Base):
    def test_missing_file_returns_none(self):
        self.assertIsNone(linkage.read_role(self.root, "不存在"))

    def test_broken_encoding_does_not_raise(self):
        d = os.path.join(self.chars, "坏角色")
        os.makedirs(d)
        with open(os.path.join(d, "settings.yml"), "wb") as f:
            f.write(b"title: \xff\xfe\x00bad\n")
        self.assertIsNone(linkage.read_role(self.root, "坏角色"),
                          "读不出来就当没有，不能把整个列表拖崩")

    def test_bound_needs_all_four_fields(self):
        self.role("半套", "title: 半套\ntts_type: gsv\nvoice_models:\n"
                          "  gsv_gpt_model_name: 'a.ckpt'\n  gsv_sovits_model_name: 'b.pth'\n")
        info = linkage.read_role(self.root, "半套")
        self.assertFalse(info["bound"], "缺参考音频和文本，不算接入完成")

    def test_roles_skips_broken_ones(self):
        self.role("好的", FULL)
        d = os.path.join(self.chars, "坏的")
        os.makedirs(d)
        with open(os.path.join(d, "settings.yml"), "wb") as f:
            f.write(b"\xff\xfe bad")
        names = [r["folder"] for r in linkage.roles(self.root)]
        self.assertIn("好的", names)
        self.assertNotIn("坏的", names)


class FailurePathTest(Base):
    """失败路径。

    这类分支最危险的不是报错，是报错的同时还说了一句假话——
    「已还原成接入前的样子」而文件其实还坏着，用户会放心地走开。
    """

    def test_refuses_to_write_when_backup_fails(self):
        p = self.role("风雪", FULL)
        before = self.read(p)
        with mock.patch.object(linkage.shutil, "copy2", side_effect=OSError("disk full")):
            r = self.bind()
        self.assertFalse(r["ok"])
        self.assertIn("什么都没写", r["msg"])
        self.assertEqual(self.read(p), before, "备份都没成，文件一个字都不能动")

    def test_replace_failure_leaves_file_untouched(self):
        p = self.role("风雪", FULL)
        before = self.read(p)
        with mock.patch.object(linkage.os, "replace", side_effect=OSError("in use")):
            r = self.bind()
        self.assertFalse(r["ok"])
        self.assertIn("原配置没动", r["msg"])
        self.assertEqual(self.read(p), before)
        self.assertFalse(os.path.exists(p + ".tmp"), "临时文件要清掉")

    def test_rollback_failure_is_not_reported_as_restored(self):
        self.role("风雪", FULL)
        real_copy2 = shutil.copy2
        state = {"n": 0}

        def flaky(src, dst, *a, **kw):
            state["n"] += 1
            if state["n"] >= 2:          # 第一次写备份，第二次是回滚
                raise OSError("disk full")
            return real_copy2(src, dst, *a, **kw)

        nothing = {"folder": "风雪", "title": "风雪", "tts_type": "gsv",
                   "bound": False, "gpt": "", "sovits": "", "wav": "", "text": ""}
        with mock.patch.object(linkage, "read_role", lambda root, folder: nothing):
            with mock.patch.object(linkage.shutil, "copy2", side_effect=flaky):
                r = linkage.bind(self.root, "风雪", self.gpt, self.sovits, self.wav, "テスト")

        self.assertFalse(r["ok"])
        self.assertNotIn("已还原成接入前的样子", r["msg"],
                         "回滚没成功就绝不能说已经还原")
        self.assertIn("回滚也失败", r["msg"])
        self.assertIn("bak_link", r["msg"], "得告诉用户备份在哪")

    def test_unbind_reports_when_restore_fails(self):
        self.role("风雪", FULL)
        self.assertTrue(self.bind()["ok"])
        with mock.patch.object(linkage.shutil, "copy2", side_effect=OSError("in use")):
            r = linkage.unbind(self.root, "风雪")
        self.assertFalse(r["ok"])
        self.assertIn("备份还在", r["msg"])
        self.assertIn("bak_link", r["msg"])

    def test_bind_refuses_unreadable_config(self):
        d = os.path.join(self.chars, "风雪")
        os.makedirs(d)
        with open(os.path.join(d, "settings.yml"), "wb") as f:
            f.write(("title: 风雪" + chr(10) + "tts_type: gsv").encode("gbk"))
        r = self.bind()
        self.assertFalse(r["ok"])
        self.assertIn("读不了", r["msg"])

    def test_unind_without_backup_reports_unreadable(self):
        d = os.path.join(self.chars, "风雪")
        os.makedirs(d)
        with open(os.path.join(d, "settings.yml"), "wb") as f:
            f.write(bytes([0xFF, 0xFE]) + b" bad")
        r = linkage.unbind(self.root, "风雪")
        self.assertFalse(r["ok"])
        self.assertIn("读不了", r["msg"])


if __name__ == "__main__":
    unittest.main()
