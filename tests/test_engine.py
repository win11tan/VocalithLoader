# -*- coding: utf-8 -*-
"""Engine 里不依赖推理服务的部分：配置读写、目录检查、自检结构。

CONFIG_PATH / LOG_DIR / OUTPUT_DIR 都是模块级常量，这里在 setUp 里换成临时
目录，避免测试动到仓库里真实的 config.json。
"""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core  # noqa: E402
import engine as engine_mod  # noqa: E402


class EngineTestBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        d = self._tmp.name
        self._saved = (engine_mod.CONFIG_PATH, engine_mod.LOG_DIR, engine_mod.OUTPUT_DIR)
        engine_mod.CONFIG_PATH = os.path.join(d, "config.json")
        engine_mod.LOG_DIR = os.path.join(d, "logs")
        engine_mod.OUTPUT_DIR = os.path.join(d, "output")
        self.logs = []

    def tearDown(self):
        engine_mod.CONFIG_PATH, engine_mod.LOG_DIR, engine_mod.OUTPUT_DIR = self._saved
        self._tmp.cleanup()

    def make(self):
        return engine_mod.Engine(emit=lambda k, d: self.logs.append(d.get("line", ""))
                                 if k == "log" else None)


class CreateDirsTest(EngineTestBase):
    def test_engine_creates_output_and_log_dirs(self):
        # 这正是 1.0.0 里漏掉的那一步：目录不存在，却要等到合成最后一步才报错
        self.assertFalse(os.path.isdir(engine_mod.OUTPUT_DIR))
        self.make()
        self.assertTrue(os.path.isdir(engine_mod.OUTPUT_DIR))
        self.assertTrue(os.path.isdir(engine_mod.LOG_DIR))


class LoadConfigTest(EngineTestBase):
    def test_defaults_when_missing(self):
        e = self.make()
        self.assertEqual(e.cfg["port"], core.DEFAULT_CONFIG["port"])
        self.assertTrue(e.cfg["batch_lines"])

    def test_reads_existing_values(self):
        with open(engine_mod.CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump({"port": 1234, "text_lang": "zh"}, f)
        e = self.make()
        self.assertEqual(e.cfg["port"], 1234)
        self.assertEqual(e.cfg["text_lang"], "zh")

    def test_corrupt_file_falls_back_and_says_so(self):
        with open(engine_mod.CONFIG_PATH, "w", encoding="utf-8") as f:
            f.write("{ this is not json")
        e = self.make()
        self.assertEqual(e.cfg["port"], core.DEFAULT_CONFIG["port"])
        self.assertTrue(any("配置文件读不出来" in line for line in self.logs))

    def test_save_then_reload(self):
        e = self.make()
        e.cfg["port"] = 9999
        e.save_config()
        e2 = self.make()
        self.assertEqual(e2.cfg["port"], 9999)


class ImportExportTest(EngineTestBase):
    def test_export_returns_json(self):
        e = self.make()
        r = e.export_config()
        self.assertTrue(r["ok"])
        self.assertEqual(json.loads(r["data"])["port"], e.cfg["port"])

    def test_import_rejects_bad_json(self):
        e = self.make()
        r = e.import_config("not json at all")
        self.assertFalse(r["ok"])
        self.assertIn("JSON", r["msg"])

    def test_import_rejects_non_object(self):
        e = self.make()
        r = e.import_config("[1, 2, 3]")
        self.assertFalse(r["ok"])

    def test_import_accepts_known_keys_only(self):
        e = self.make()
        r = e.import_config(json.dumps({"port": 7777, "definitely_not_a_field": 1}))
        self.assertTrue(r["ok"])
        self.assertEqual(e.cfg["port"], 7777)
        self.assertNotIn("definitely_not_a_field", e.cfg)


class DirWritableTest(EngineTestBase):
    def test_writable_dir(self):
        e = self.make()
        self.assertTrue(e._dir_writable(os.path.join(self._tmp.name, "somewhere")))

    def test_unwritable_or_broken_path(self):
        # 以前这里写的是 Z:\definitely\not\available：Windows 上确实不可写，
        # 但 Linux 会把整串当成一个合法文件名，在当前目录里建出来，测试就红了。
        # 拿一个普通文件当目录用，哪个平台都建不出来。
        e = self.make()
        blocker = os.path.join(self._tmp.name, "blocker")
        with open(blocker, "w", encoding="utf-8") as f:
            f.write("x")
        self.assertFalse(e._dir_writable(os.path.join(blocker, "sub")))

    def test_does_not_leave_probe_file(self):
        e = self.make()
        target = os.path.join(self._tmp.name, "probe")
        self.assertTrue(e._dir_writable(target))
        self.assertEqual(os.listdir(target), [])


class AtomicSaveTest(EngineTestBase):
    def test_save_writes_full_file(self):
        e = self.make()
        e.cfg["port"] = 9876
        e.save_config()
        with open(engine_mod.CONFIG_PATH, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["port"], 9876)

    def test_failed_save_keeps_previous_file_intact(self):
        # 旧写法是先用 "w" 把原文件截断再往里 dump，中途一抛异常就只剩半截
        # JSON，下次启动读不出来，设置全部退回默认。改成先写 .tmp 再 replace
        # 之后，失败时原文件必须还是上一次完整的那份。
        e = self.make()
        e.cfg["port"] = 4321
        e.save_config()
        with open(engine_mod.CONFIG_PATH, encoding="utf-8") as f:
            good = f.read()

        e.cfg["not_serialisable"] = {1, 2, 3}   # set 没法 json 序列化
        e.save_config()

        with open(engine_mod.CONFIG_PATH, encoding="utf-8") as f:
            after = f.read()
        self.assertEqual(after, good, "保存失败不该动到原来的文件")
        self.assertEqual(json.loads(after)["port"], 4321)
        self.assertFalse(os.path.isfile(engine_mod.CONFIG_PATH + ".tmp"),
                         "失败后不该把临时文件留下")

    def test_no_tmp_file_left_after_success(self):
        e = self.make()
        e.save_config()
        self.assertFalse(os.path.isfile(engine_mod.CONFIG_PATH + ".tmp"))


class SelfCheckTest(EngineTestBase):
    def test_returns_four_tuple_per_item(self):
        e = self.make()
        items = e.self_check()
        self.assertTrue(items)
        for it in items:
            self.assertEqual(len(it), 4, "每项应当是 [名称, 是否正常, 说明, 是否必需]")
            name, ok, detail, required = it
            self.assertIsInstance(name, str)
            self.assertIsInstance(ok, bool)
            self.assertIsInstance(required, bool)

    def test_output_and_log_dirs_are_required_items(self):
        e = self.make()
        names = [it[0] for it in e.self_check()]
        self.assertIn("输出目录", names)
        self.assertIn("日志目录", names)

    def test_ffmpeg_is_optional(self):
        e = self.make()
        rows = {it[0]: it for it in e.self_check()}
        self.assertFalse(rows["ffmpeg"][3], "ffmpeg 只影响导 mp3，不该算必需")

    def test_missing_requests_is_blocking(self):
        e = self.make()
        saved = engine_mod.requests
        try:
            engine_mod.requests = None
            items = e.self_check()
            rows = {it[0]: it for it in items}
            self.assertFalse(rows["requests 模块"][1])
            self.assertTrue(rows["requests 模块"][3])
        finally:
            engine_mod.requests = saved

    def test_version_is_listed_first(self):
        # 用户报问题的时候经常说不清自己在用哪一版。自检清单是唯一一个
        # 他会主动截图的地方，所以版本必须出现在这里，而且排第一行。
        e = self.make()
        items = e.self_check()
        self.assertEqual(items[0][0], "VocalithLoader")
        self.assertEqual(items[0][2], core.APP_VERSION)
        self.assertTrue(items[0][1], "版本行只是拿来显示的，不该显示成失败")
        self.assertFalse(items[0][3], "版本不该算必需项，不该拦着人用")

    def test_weight_path_that_no_longer_exists_is_flagged(self):
        # 以前这两个只判断配置里填没填字符串。文件被挪走、盘符变了之后
        # 自检照样打勾，用户要到合成最后一步才看到报错。
        e = self.make()
        e.cfg["gpt_path"] = os.path.join(self._tmp.name, "gone.ckpt")
        e.cfg["sovits_path"] = os.path.join(self._tmp.name, "gone.pth")
        rows = {it[0]: it for it in e.self_check()}
        self.assertFalse(rows["GPT 权重"][1], "文件不存在时不该判为正常")
        self.assertFalse(rows["SoVITS 权重"][1], "文件不存在时不该判为正常")
        self.assertTrue(rows["GPT 权重"][3], "权重缺失应当拦住人")

    def test_weight_path_that_exists_passes(self):
        e = self.make()
        p = os.path.join(self._tmp.name, "ok.ckpt")
        with open(p, "wb") as f:
            f.write(b"x")
        e.cfg["gpt_path"] = p
        e.cfg["sovits_path"] = p
        rows = {it[0]: it for it in e.self_check()}
        self.assertTrue(rows["GPT 权重"][1])
        self.assertTrue(rows["SoVITS 权重"][1])


class ProgressTest(EngineTestBase):
    """进度条要真的动。

    踩过的坑：服务端那句「前端处理后的文本」是每句**开始前**打的，早先被当成
    「做完一句」来数。单句合成时标记一出现就有 done == total，进度条立刻顶到
    99%，然后整段推理（显卡上几秒、CPU 上几十秒）一格不动，看着像卡死了。
    """

    def _bar(self, e, seconds, append_after=None):
        """跑一会儿 watch_progress，收集它推上去的进度值。"""
        seen = []
        text = []
        e.busy = True

        def grab(v, t="", mode="determinate"):
            seen.append(v)
            text.append(t)

        e.progress = grab
        th = threading.Thread(target=e.watch_progress, daemon=True)
        th.start()
        if append_after:
            time.sleep(seconds / 2.0)
            self._mark(append_after)
            time.sleep(seconds / 2.0)
        else:
            time.sleep(seconds)
        e.busy = False
        th.join(timeout=2.0)
        return seen, text

    def _mark(self, sentence):
        with open(os.path.join(engine_mod.LOG_DIR, "api_out.log"), "a",
                  encoding="utf-8") as f:
            f.write("前端处理后的文本(每句): ['%s']\n" % sentence)

    def test_single_sentence_does_not_jump_to_full(self):
        e = self.make()
        self._mark("只有一句")
        e.prog_total = 1
        e.prog_offset = 0
        e.prog_err_offset = 0
        e.prog_est = 10
        seen, _ = self._bar(e, 0.6)
        self.assertTrue(seen, "进度线程一个值都没推")
        self.assertLess(seen[0], 0.9,
                        "第一句刚开始就快满格，说明那个标记又被当成「已经做完」了")

    def test_second_sentence_moves_the_bar_past_half(self):
        e = self.make()
        self._mark("第一句")
        e.prog_total = 2
        e.prog_offset = 0
        e.prog_err_offset = 0
        e.prog_est = 60          # 拉长估算时间，让耗时兜底几乎不参与
        seen, text = self._bar(e, 0.8, append_after="第二句")
        self.assertLess(seen[0], 0.1, "第一句还没跑完，进度不该先跳")
        self.assertGreater(seen[-1], 0.4, "第二句已经开始了，进度该过一半")
        self.assertFalse(any("已完成" in t for t in text),
                         "句子才刚开始处理，不能说已完成")

    def test_last_sentence_is_not_reported_as_done(self):
        # 最后一句正在跑的时候，界面只能说「正在合成最后一句」，
        # 不能把「已完成 N/N」摆出来，否则用户会以为卡在收尾不动
        e = self.make()
        self._mark("第一句")
        e.prog_total = 1
        e.prog_offset = 0
        e.prog_err_offset = 0
        e.prog_est = 30
        _, text = self._bar(e, 0.5)
        self.assertTrue(text)
        self.assertFalse(any("已完成" in t for t in text))


class CancelTest(EngineTestBase):
    def test_refused_when_nothing_is_running(self):
        e = self.make()
        e.busy = False
        r = e.cancel_synth()
        self.assertFalse(r["ok"], "没在合成的时候点停止，应该什么都不做")

    def test_stop_clears_busy_and_bumps_generation(self):
        e = self.make()
        e.busy = True
        before = e._synth_gen
        r = e.cancel_synth()
        self.assertTrue(r["ok"])
        self.assertFalse(e.busy, "停止后界面要立刻恢复可用，不能等请求回来")
        self.assertEqual(e._synth_gen, before + 1,
                         "代数要变，否则还在跑的那次回来会当成自己没被停过")

    def test_stale_worker_sees_changed_generation(self):
        # 合成开始时记下 my_gen；用户点停止后代数变了。那个迟到的请求回来时
        # 一比对就知道自己作废了，不会把结果写盘，也不会去动 busy。
        e = self.make()
        e._synth_gen += 1
        my_gen = e._synth_gen
        e.busy = True
        e.cancel_synth()
        self.assertNotEqual(e._synth_gen, my_gen)
        self.assertFalse(e.busy)


class PortProbeTest(EngineTestBase):
    """9880 上蹲着的是谁。

    判错的代价是双向的：把真服务当外人，用户点了「结束它」就白杀掉一份能用的；
    把外人当服务，后面每次合成都会莫名其妙失败。
    """

    def _routes(self, table):
        """按 URL 尾部返回假响应，值是异常实例就抛出来。"""
        orig = engine_mod.requests.get

        def fake(url, **kw):
            for suffix, resp in table.items():
                if url.endswith(suffix):
                    if isinstance(resp, Exception):
                        raise resp
                    return resp
            raise AssertionError("没预料到的请求：" + url)

        engine_mod.requests.get = fake
        self.addCleanup(setattr, engine_mod.requests, "get", orig)

    def test_recognises_service_behind_a_forwarder(self):
        # 中间夹一层转发时 server 头是中间层的名字，/tts 也照样 500，
        # 光看这两样会把能用的服务判成外人
        e = self.make()
        self._routes({
            "/openapi.json": _FakeResp(200, "application/json", '{"paths": {"/tts": {}}}'),
            "/tts": _FakeResp(500, "text/plain; charset=utf-8", "Internal Server Error",
                              {"server": "BaseHTTP/0.6 Python/3.14",
                               "content-type": "text/plain; charset=utf-8"}),
        })
        self.assertTrue(e.probe_service(),
                        "转发后面还是真服务，不能因为 server 头换人就判成外人")

    def test_plain_http_server_is_not_the_service(self):
        e = self.make()
        self._routes({
            "/openapi.json": _FakeResp(404, "text/html", "not found"),
            "/tts": _FakeResp(500, "text/plain", "Internal Server Error",
                              {"server": "BaseHTTP/0.6 Python/3.14",
                               "content-type": "text/plain"}),
        })
        self.assertFalse(e.probe_service())

    def test_openapi_missing_falls_back_to_uvicorn_header(self):
        e = self.make()
        self._routes({
            "/openapi.json": requests.ConnectionError("no route"),
            "/tts": _FakeResp(405, "application/json", "{}", {"server": "uvicorn"}),
        })
        self.assertTrue(e.probe_service(), "openapi 拿不到时，老判据还得兜底")

    def test_port_owner_on_free_port(self):
        e = self.make()
        e.cfg["host"] = "127.0.0.1"
        e.cfg["port"] = 60123
        info = e.port_owner()
        self.assertEqual(info["pid"], 0, "空端口没有主人，别瞎编一个")
        self.assertFalse(info["self"])
        self.assertEqual(info["port"], 60123)
        for k in ("name", "exe", "gsv"):
            self.assertIn(k, info, "返回结构要稳定，前端按这几个字段摆文案")

    def test_port_state_is_free_when_nobody_listens(self):
        e = self.make()
        e.cfg["host"] = "127.0.0.1"
        e.cfg["port"] = 60123
        st = e.port_state()
        self.assertEqual(st["state"], "free")
        self.assertIsNone(st["owner"])


class LinkTestRestoreTest(EngineTestBase):
    """测完要把服务端的权重切回自己的配置。

    切不回去不能装没事：用户下一次点合成，听到的是别的角色的声音，
    而他会以为是模型坏了。
    """

    def _run(self, restore_ok):
        e = self.make()
        e.link_root = r"X:\LingChat"
        info = {"folder": "风雪", "title": "风雪", "tts_type": "gsv", "bound": True,
                "gpt": "g.ckpt", "sovits": "s.pth", "wav": "r.wav", "text": "t"}
        with mock.patch.object(engine_mod.linkage, "read_role", return_value=info),                 mock.patch.object(e, "port_state", return_value={"state": "gsv", "owner": {}}),                 mock.patch.object(e, "_restore_own_weights", return_value=restore_ok),                 mock.patch.object(engine_mod, "requests") as rq:
            rq.get.return_value.ok = True
            rq.post.return_value.status_code = 200
            rq.post.return_value.content = b"RIFF" + bytes(64)
            return e.lingchat_test("风雪")

    def test_says_so_when_own_weights_not_restored(self):
        r = self._run(False)
        self.assertTrue(r["ok"], "这次测试本身是成功的")
        self.assertIn("没能切回", r["msg"], "没切回去就得说出来")

    def test_clean_message_when_restored(self):
        r = self._run(True)
        self.assertTrue(r["ok"])
        self.assertNotIn("没能切回", r["msg"])


class _FakeResp:
    def __init__(self, status=200, ctype="application/json", text="", headers=None):
        self.status_code = status
        self.headers = headers if headers is not None else {"content-type": ctype}
        self.text = text


class FriendlyErrorTest(unittest.TestCase):
    """异常写进日志之前要翻成人话。

    requests 的连接失败动辄一屏幕英文，直接甩进面板用户只会更慌；
    但一点原始线索都不留又没法排查，所以人话在前、异常类型在括号里。
    """

    def test_connection_failure_becomes_a_sentence(self):
        e = ConnectionError(
            "HTTPConnectionPool(host='127.0.0.1', port=9880): Max retries exceeded "
            "with url: /tts (Caused by NewConnectionError('...Failed to establish "
            "a new connection: [WinError 10061]'))")
        out = core.friendly_error(e)
        self.assertIn("连不上", out)
        self.assertIn("ConnectionError", out)
        self.assertNotIn("HTTPConnectionPool", out, "英文机器腔不该露出来")

    def test_permission_error_tells_you_what_to_do(self):
        out = core.friendly_error(PermissionError(13, "Permission denied"))
        self.assertIn("权限", out)

    def test_chinese_message_is_kept_as_is(self):
        # 我们自己写的中文提示已经是给用户看的，不能再套一层壳
        msg = "服务端拒绝（400）：参考音频在3~10秒范围外"
        self.assertEqual(core.friendly_error(RuntimeError(msg)), msg)

    def test_unknown_error_keeps_original_text(self):
        out = core.friendly_error(ValueError("something odd"))
        self.assertIn("something odd", out)
        self.assertIn("ValueError", out)


if __name__ == "__main__":
    unittest.main()
