import json
import tempfile
import unittest
from pathlib import Path
from history import merge, read_codex, read_claude, record, write_archive


class HistoryTest(unittest.TestCase):
    def test_identical_text_from_independent_conversations_is_preserved(self):
        a = record('codex', 'one', 'user', 'Pode fazer', 1, 'a')
        b = record('claude', 'two', 'user', 'Pode fazer', 1, 'b')
        self.assertEqual(len(merge([a, b, a])), 2)

    def test_timestamp_sort_is_independent_of_source_read_order(self):
        a = record('codex', 'one', 'user', 'primeira', 1, 'a')
        b = record('claude', 'two', 'assistant', 'segunda', 2, 'b')
        self.assertEqual(merge([b, a]), [a, b])

    def test_codex_excludes_harness_context_and_private_analysis(self):
        rows = [
            {'type':'response_item','timestamp':'2026-11-30T10:00:00Z','payload':{'type':'message','role':'user','content':[{'type':'input_text','text':'contexto'},{'type':'input_text','text':'pedido'}],'internal_chat_message_metadata_passthrough':{'content_item_kinds':['agents_md.instructions','user.text']}}},
            {'type':'response_item','payload':{'type':'message','role':'assistant','channel':'analysis','content':[{'type':'output_text','text':'privado'}]}}
        ]
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'source.jsonl';p.write_text('\n'.join(json.dumps(row) for row in rows))
            self.assertEqual([m['text'] for m in read_codex(p,'one')],['pedido'])

    def test_claude_tool_outputs_are_not_impersonated_as_user_messages(self):
        rows=[{'type':'user','uuid':'a','message':{'role':'user','content':[{'type':'tool_result','content':'tool'},{'type':'text','text':'pedido'}]}}, {'type':'assistant','isSidechain':True,'message':{'role':'assistant','content':[{'type':'text','text':'child'}]}}]
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'source.jsonl';p.write_text('\n'.join(json.dumps(row) for row in rows))
            self.assertEqual([m['text'] for m in read_claude(p,'one')],['pedido'])

    def test_archive_is_private_and_does_not_modify_sources(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'merged.json';data=write_archive(p,[record('codex','one','user','teste',1,'a')],[])
            self.assertEqual(p.stat().st_mode & 0o777,0o600)
            self.assertEqual(data['status'],'staging-not-published')


if __name__=='__main__':unittest.main()
