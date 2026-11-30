# -*- coding: utf-8 -*-
"""把当前模型接进 LingChat 这类外部客户端。

LingChat 每个角色一个 settings.yml，里面 tts_type 和 voice_models 下四个
gsv_ 字段决定用哪套 GPT-SoVITS 权重和哪段参考音频。这里只做三件事：
找到它、把那四个字段写对、写坏了能退回去。

不引入 yaml 依赖：文件格式是固定的几行，按行改比整体重写安全，
用户手写的注释和顺序都能原样留着。
"""
import os
import re
import shutil
import subprocess
import time

CLIENT_NAME = "LingChat"
EXE_NAME = "ling_chat.exe"
CHARS_REL = os.path.join("data", "game_data", "characters")

# 四个量必须一起写：只写权重不写参考音频，出来的音色就是错的
GSV_FIELDS = ("gpt_model_name", "sovits_model_name", "voice_filename", "voice_text")


def _is_client_dir(path):
    return bool(path) and os.path.isfile(os.path.join(path, EXE_NAME))


def find_client():
    """找一个能用的 LingChat 目录。

    优先从正在跑的进程里读，那是唯一确定的位置；没在跑就翻几个常见地方。
    """
    try:
        import psutil
        for p in psutil.process_iter(["name", "exe"]):
            if (p.info.get("name") or "").lower() == EXE_NAME:
                exe = p.info.get("exe") or ""
                if _is_client_dir(os.path.dirname(exe)):
                    return os.path.dirname(exe)
    except Exception:
        pass

    bases = []
    for drive in "CDEFG":
        bases.append(os.path.join(drive + ":", CLIENT_NAME))
        bases.append(os.path.join(drive + ":", "LingChat"))
    for b in bases:
        if _is_client_dir(b):
            return b
    return ""


def chars_dir(root):
    return os.path.join(root, CHARS_REL)


def roles(root):
    """列出客户端里的角色。

    返回 [{folder, title, tts_type, bound}]，bound 表示四个 gsv 字段是否齐全。
    """
    d = chars_dir(root)
    if not os.path.isdir(d):
        return []
    out = []
    for name in sorted(os.listdir(d)):
        p = os.path.join(d, name, "settings.yml")
        if not os.path.isfile(p):
            continue
        info = read_role(root, name)
        if info:
            out.append(info)
    return out


def _read_lines(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read().splitlines()


def read_role(root, folder):
    p = os.path.join(chars_dir(root), folder, "settings.yml")
    if not os.path.isfile(p):
        return None
    try:
        lines = _read_lines(p)
    except Exception:
        return None

    tts_type = ""
    title = ""
    vals = {}
    for line in lines:
        m = re.match(r"^tts_type:\s*(\S*)\s*$", line)
        if m:
            tts_type = m.group(1)
        m = re.match(r"^title:\s*(.*)$", line)
        if m:
            title = m.group(1).strip().strip("'\"")
        m = re.match(r"^\s+gsv_(\w+):\s*(.*)$", line)
        if m and m.group(1) in GSV_FIELDS:
            vals[m.group(1)] = _clean(m.group(2))

    bound = all(vals.get(k) for k in GSV_FIELDS)
    return {
        "folder": folder,
        "title": title or folder,
        "tts_type": tts_type,
        "bound": bound,
        "gpt": vals.get("gpt_model_name", ""),
        "sovits": vals.get("sovits_model_name", ""),
        "wav": vals.get("voice_filename", ""),
        "text": vals.get("voice_text", ""),
    }


def _clean(raw):
    raw = (raw or "").strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "'\"":
        return raw[1:-1]
    return "" if raw in ("null", "~") else raw


def _yaml_str(s):
    # 单引号是 YAML 的字面量，反斜杠不会被当转义，Windows 路径正好用
    return "'" + (s or "").replace("'", "''") + "'"


def _set_line(lines, pattern, newline):
    """按行替换，命中返回 True。"""
    for i, line in enumerate(lines):
        if re.match(pattern, line):
            lines[i] = newline
            return True
    return False


def bind(root, folder, gpt, sovits, wav, text):
    """把一套权重加参考写进某个角色。

    四个字段要么全写，要么一个都不写——半套配置比不配更糟，
    因为客户端不会报错，只会出一段不像那个角色的声音。
    """
    # 全是空格也算没填：写进去会变成空的 voice_text，客户端拿它去做参考文本，
    # 合成出来不是那个角色的声音，还可能直接报参数错
    gpt = (gpt or "").strip()
    sovits = (sovits or "").strip()
    wav = (wav or "").strip()
    text = (text or "").strip()
    missing = [n for n, v in (("GPT 权重", gpt), ("SoVITS 权重", sovits),
                              ("参考音频", wav), ("参考文本", text)) if not v]
    if missing:
        return {"ok": False, "msg": "还差 %s，不能接入" % "、".join(missing)}
    for label, p in (("GPT 权重", gpt), ("SoVITS 权重", sovits), ("参考音频", wav)):
        if not os.path.isfile(p):
            return {"ok": False, "msg": "%s 不存在：%s" % (label, p)}

    path = os.path.join(chars_dir(root), folder, "settings.yml")
    if not os.path.isfile(path):
        return {"ok": False, "msg": "找不到这个角色的配置：%s" % path}

    lines = _read_lines(path)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    backup = path + ".bak_link_" + stamp
    # 一秒内接两次会撞名，撞了就覆盖掉前一个备份，回退时少一档
    n = 2
    while os.path.exists(backup):
        backup = path + ".bak_link_%s_%d" % (stamp, n)
        n += 1
    shutil.copy2(path, backup)

    if not _set_line(lines, r"^tts_type:", "tts_type: gsv"):
        lines.append("tts_type: gsv")

    fields = (("gpt_model_name", gpt), ("sovits_model_name", sovits),
              ("voice_filename", wav), ("voice_text", text))
    wrote = 0
    for key, val in fields:
        if _set_line(lines, r"^\s+gsv_%s:" % key, "  gsv_%s: %s" % (key, _yaml_str(val))):
            wrote += 1

    # 老配置里可能还没有这四个字段，挪到 voice_models: 下面补上
    if wrote < 4:
        for i, line in enumerate(lines):
            if re.match(r"^voice_models:\s*$", line):
                extra = []
                for key, val in fields:
                    if not any(re.match(r"^\s+gsv_%s:" % key, l) for l in lines):
                        extra.append("  gsv_%s: %s" % (key, _yaml_str(val)))
                if extra:
                    lines[i + 1:i + 1] = extra
                break
        else:
            # 整份配置里连 voice_models: 都没有。以前这里什么也不补，文件原样存回去
            # 还报「已接入」——客户端找不到权重，用户以为配好了，最难查的一类
            lines.append("voice_models:")
            for key, val in fields:
                lines.append("  gsv_%s: %s" % (key, _yaml_str(val)))

    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines).rstrip("\n") + "\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)

    # 落盘以后回读一遍：行替换是照着格式猜的，猜错时文件改了、值没改，
    # 不核对就会一路「已接入」到客户端里才发现声音没变
    got = read_role(root, folder)
    bad = (not got or not got["bound"]
           or (got.get("gpt") or "") != gpt
           or (got.get("sovits") or "") != sovits
           or (got.get("wav") or "") != wav
           or (got.get("text") or "").strip() != text.strip())
    if bad:
        try:
            shutil.copy2(backup, path)
        except Exception:
            pass
        return {"ok": False, "msg": "写进去了但读回来对不上，已还原成接入前的样子"}

    _trim_backups(os.path.dirname(path))
    return {"ok": True, "msg": "已接入 %s" % folder, "backup": backup}


def _trim_backups(d, keep=5):
    """备份留几个够回退就行。接十次留十个，用户面对一堆时间戳反而不敢点恢复。

    最先那份单独留着：它才是接入之前的状态，断开时要用它，
    中间那些只是历次重接的中间态。
    """
    try:
        items = sorted(f for f in os.listdir(d) if f.startswith("settings.yml.bak_link_"))
    except Exception:
        return
    if len(items) <= keep:
        return
    # items[0] 不动，其余只留最新 keep-1 份
    for f in items[1:-(keep - 1) if keep > 1 else items]:
        try:
            os.remove(os.path.join(d, f))
        except Exception:
            pass


def unbind(root, folder):
    """还原成接入之前的样子。没有备份就只把四个字段清空。

    恢复的是**最早**那份备份：接十次留十份，恢复最新那份只会退回上一次接入，
    点「断开接入」的人要的是原本的配置，不是上一次接入的配置。
    修剪备份时最先那份单独留着，就是为了这一步。
    """
    d = os.path.join(chars_dir(root), folder)
    path = os.path.join(d, "settings.yml")
    if not os.path.isfile(path):
        return {"ok": False, "msg": "找不到这个角色的配置"}

    backups = sorted(f for f in os.listdir(d)
                     if f.startswith("settings.yml.bak_link_"))
    if backups:
        shutil.copy2(os.path.join(d, backups[0]), path)
        return {"ok": True, "msg": "已还原成接入最初的样子（%s）" % backups[0]}

    lines = _read_lines(path)
    for key in GSV_FIELDS:
        _set_line(lines, r"^\s+gsv_%s:" % key, "  gsv_%s: ''" % key)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines).rstrip("\n") + "\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    # 同样回读：字段不存在时行替换一处也命中不了，照着报成功等于骗人
    got = read_role(root, folder)
    if got and got["bound"]:
        return {"ok": False, "msg": "四个字段没清掉，这份配置结构不常见，建议手动改"}
    return {"ok": True, "msg": "没有找到备份，已把四个字段清空"}


def ping(host="127.0.0.1", port=9880, timeout=1.2):
    """客户端会连的那个端口通不通。"""
    import socket
    try:
        s = socket.create_connection((host, int(port)), timeout=timeout)
        s.close()
        return True
    except Exception:
        return False
