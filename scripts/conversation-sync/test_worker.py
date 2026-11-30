import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
from history import read_claude,read_codex,record
from worker import append_claude,extend,running,codex_pins

class WorkerTests(unittest.TestCase):
    def test_native_app_paths_detect_open_codex_without_matching_helpers(self):
        processes='/Applications/ChatGPT.app/Contents/MacOS/ChatGPT\n/Applications/Claude.app/Contents/Helpers/chrome-native-host\n'
        with patch('worker.subprocess.check_output',return_value=processes):
            self.assertTrue(running('ChatGPT'))
            self.assertFalse(running('Claude'))
    def test_retired_pins_are_removed_without_archiving_originals(self):
        rpc=Mock()
        rpc.call.return_value={'data':[{'id':'pinned','name':'Pinned'}]}
        ledger={'originalCodexPins':['old'],'groups':{'chat':{'codexThreadId':'current'}}}
        codex_pins(rpc,ledger)
        self.assertEqual(ledger['codexPinsApplied'],['current'])
        self.assertNotIn('thread/archive',[c.args[0] for c in rpc.call.call_args_list])
        rpc.call.assert_any_call('thread/section/move',{'threadId':'old','sectionId':None})
    def test_replay_is_idempotent_and_conflicts_preserve_old(self):
        m=record('claude','one','user','decisão',1,'a')
        self.assertEqual(extend([m],[m]),[m])
        with self.assertRaises(ValueError):extend([m],[dict(m,text='reescrita')])
        self.assertEqual(m['text'],'decisão')
    def test_native_claude_and_tool_records_remain_unchanged(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);path=root/'session.jsonl'
            row={'type':'user','uuid':'native','sessionId':'session','timestamp':'2026-11-30T12:00:00Z','message':{'role':'user','content':'mensagem nativa'}}
            prefix=json.dumps(row)+'\n'+json.dumps({'type':'progress','uuid':'tool-record'})+'\n';path.write_text(prefix)
            group={'canonicalPath':str(path),'canonicalClaudeId':'session','cwd':str(root)}
            incoming=list(read_claude(path,'session'))+[record('codex','other','assistant','externa',2,'b')]
            with patch('worker.STATE',root):
                self.assertEqual(append_claude(group,incoming),1)
                self.assertEqual(append_claude(group,incoming),0)
            self.assertTrue(path.read_text().startswith(prefix))
            self.assertEqual(len(list(read_claude(path,'session',skip_imports=True))),1)
    def test_imported_codex_turns_do_not_echo(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'codex.jsonl'
            rows=[{'type':'event_msg','payload':{'type':'task_started','turn_id':'external-import-turn-1'}},{'type':'response_item','payload':{'type':'message','role':'user','content':[{'type':'input_text','text':'importada'}]}},{'type':'event_msg','payload':{'type':'task_started','turn_id':'native-turn'}},{'type':'response_item','payload':{'type':'message','id':'native','role':'user','content':[{'type':'input_text','text':'nova'}]}}]
            path.write_text('\n'.join(json.dumps(r) for r in rows))
            self.assertEqual([m['text'] for m in read_codex(path,'one',skip_imports=True)],['nova'])

if __name__=='__main__':unittest.main()
