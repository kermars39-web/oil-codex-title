"""命名快照的窗口边界、内容指纹和长对话清洗成本。"""
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import oil_codex_title as title


def user(text):
    return {"type": "userMessage", "content": [{"type": "text", "text": text}]}


def reply(text):
    return {"type": "agentMessage", "phase": "final_answer", "text": text}


def long_thread(count=500):
    return {"turns": [{"id": str(i), "items": [
        user(f"要求 {i} " + "甲" * 200), reply(f"答复 {i} " + "乙" * 800)
    ]} for i in range(count)]}


class SnapshotTests(unittest.TestCase):
    def test_long_thread_cleans_only_recent_window_and_first_goal(self):
        thread = long_thread()
        with patch.object(title, "clean_text", wraps=title.clean_text) as clean:
            result = title.snapshot(thread, title.DEFAULTS)
        self.assertLessEqual(clean.call_count, 11)
        self.assertEqual(result["context"]["original_goal"], "要求 0 " + "甲" * 200)
        self.assertEqual([t["id"] for t in result["context"]["recent_turns"]],
                         ["495", "496", "497", "498", "499"])

    def test_sparse_turns_preserve_goal_order_and_full_fingerprint(self):
        text = "长" * 900
        thread = {"turns": [
            {"id": "a", "items": [user("<skill>说明</skill>"), reply("无用户内容")]},
            {"id": "b", "items": [reply("忽略"), user("  "), user("## My request:\n" + text), user("补充")]},
            {"id": "c", "items": [user("一"), reply(text)]},
            {"id": "d", "items": [reply("只有回复")]},
            {"id": "e", "items": [user("二"), {"type": "commandExecution"}, user("继续")]},
            {"id": "f", "items": [user("三"), {"type": "agentMessage", "phase": "commentary", "text": "过程"}]},
            {"id": "g", "items": []},
        ]}
        config = {**title.DEFAULTS, "recent_turns": 3}
        result = title.snapshot(thread, config)
        self.assertEqual(result["context"]["original_goal"], "长" * 800)
        self.assertEqual(result["latest_id"], "g")
        effective = [
            {"id": "c", "messages": [{"role": "user", "text": "一"}, {"role": "assistant", "text": text}]},
            {"id": "e", "messages": [{"role": "user", "text": "二"}, {"role": "user", "text": "继续"}]},
            {"id": "f", "messages": [{"role": "user", "text": "三"}]},
        ]
        signature = json.dumps({"policy_version": title.POLICY_VERSION, "title_style": "emoji",
                                "project_hint": "", "latest_id": "g", "effective": effective},
                               ensure_ascii=False, sort_keys=True)
        self.assertEqual(result["fingerprint"], hashlib.sha256(signature.encode()).hexdigest())
        effective[0]["messages"][1]["text"] = text[:500]
        self.assertEqual(result["context"]["recent_turns"], effective)
        thread["turns"][2]["items"][1]["text"] += "尾部修改"
        changed = title.snapshot(thread, config)
        self.assertEqual(changed["context"], result["context"])
        self.assertNotEqual(changed["fingerprint"], result["fingerprint"])

    def test_exact_window_with_only_empty_user_messages_before_it(self):
        turns = [{"id": "empty", "items": [user("  "), reply("无用户内容")]}]
        for count in (0, 1, 3, 4, 5):
            with self.subTest(count=count):
                thread = {"turns": turns + long_thread(count)["turns"]}
                config = {**title.DEFAULTS, "recent_turns": max(3, count)}
                result = title.snapshot(thread, config)
                self.assertEqual(result["has_messages"], count > 0)
                self.assertEqual(len(result["context"]["recent_turns"]), count)
                self.assertEqual(result["context"]["original_goal"], "要求 0 " + "甲" * 200 if count else "")
