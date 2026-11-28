import json
import time
import unittest

from limites_ia import coord_signal, coordinator as coord


class CommunicationTests(unittest.TestCase):
    def test_totals_attribute_brief_to_sender_and_report_to_responder(self):
        run = coord.Run('one', 'claude', 'consult', 'done', 'demo', coord.Exchange('codex', 30, 70, 400))
        count, words, agents = coord.communication(coord.State(runs=(run,), observed=(run, run)))
        self.assertEqual((count, words), (2, 100))
        self.assertEqual(agents, [('Claude Code', 70, 400), ('Codex', 30, None)])

    def test_pending_handoff_is_not_counted_as_sent(self):
        data = coord_signal.exchange_counts({'status': 'waiting_handoff', 'prompt_words': 200, 'sender': 'codex'})
        self.assertEqual(data, {'sender':'codex'})

    def test_old_notices_leave_metrics_from_disk(self):
        run = coord.Run('one', 'claude', 'consult', 'done', 'demo', coord.Exchange('codex', 30, 70, 400))
        notice = coord.decode_notice(json.dumps(dict(id='one', agent='claude', role='consult',
            status='done', project='demo', time=time.time())).encode())
        state = coord.merge_notices(coord.State(observed=(run,)), [notice])
        self.assertEqual(state.runs[0].exchange, run.exchange)

    def test_report_and_token_counts_are_separate(self):
        data = coord_signal.exchange_counts({'status':'done','role':'consult','prompt_words':8,
            'usage': {'input_tokens': 200, 'cached_input_tokens': 60, 'output_tokens': 40}},
            {'status':'ok', 'plan':'Plan de prueba'})
        self.assertEqual(data, {'sent': 8, 'reply': 3, 'tokens': 240})
