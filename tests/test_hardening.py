import hashlib
import io
import json
import unittest
from unittest import mock

from mnemosyne.server import HonchoHTTPStore, StaticClient, main


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.store = HonchoHTTPStore('http://example.test', 'workspace', 'observer', 'observed')

    def test_malformed_responses_fail_safely(self):
        for response in (None, [], {}, {'items': None}, {'items': [None]},
                         {'items': ['bad']}, {'items': [{}]},
                         {'items': [{'id': 'r', 'content': None}]}):
            with self.subTest(response=response), mock.patch.object(self.store, '_post', return_value=response):
                with self.assertRaises(RuntimeError):
                    self.store.read('r')
        for method, args in ((self.store.search, ('q', 1)), (self.store.conclude, ('agent', 'fact'))):
            for response in (None, {}, [None], [{}], [{'id': 'r', 'content': None}]):
                with self.subTest(method=method.__name__, response=response), mock.patch.object(self.store, '_post', return_value=response):
                    with self.assertRaises(RuntimeError):
                        method(*args)

    def test_http_bodies_preserve_scope(self):
        row = {'id': 'r', 'content': 'fact'}
        replies = [[row], {'items': [row]}, [row]]
        with mock.patch('urllib.request.urlopen') as opening:
            opening.return_value.__enter__.return_value.read.side_effect = [json.dumps(r).encode() for r in replies]
            self.store.search('query', 100)
            self.store.read('r')
            self.store.conclude('agent', ' fact ')
        requests = [c.args[0] for c in opening.call_args_list]
        bodies = [json.loads(r.data) for r in requests]
        pair = {'observer_id': 'observer', 'observed_id': 'observed'}
        self.assertEqual(bodies[0], {'query': 'query', 'top_k': 50, 'filters': pair})
        self.assertEqual(bodies[1], {'filters': dict(pair, id={'in': ['r']})})
        written = bodies[2]['conclusions'][0]
        self.assertEqual({k: written[k] for k in pair}, pair)
        self.assertTrue(written['content'].startswith('[mnemosyne source=agent;'))
        self.assertTrue(written['content'].endswith('] fact'))
        self.assertEqual([r.method for r in requests], ['POST'] * 3)
        self.assertTrue(requests[1].full_url.endswith('/list?page=1&size=1'))

    def test_invalid_json_is_sanitized(self):
        with mock.patch('urllib.request.urlopen') as opening:
            opening.return_value.__enter__.return_value.read.return_value = b'private invalid json'
            with self.assertRaisesRegex(RuntimeError, '^Invalid Honcho JSON response$'):
                self.store.search('q', 1)

    def test_startup_diagnostic_redacts_untrusted_details(self):
        with mock.patch.dict('os.environ', {'MNEMOSYNE_TOKEN': 'private-token'}, clear=True), mock.patch('mnemosyne.server.load_config', side_effect=ValueError('private-persona')), mock.patch('sys.stderr', new_callable=io.StringIO) as output:
            self.assertEqual(main(), 1)
        self.assertIn('MNEMOSYNE_CONFIG', output.getvalue())
        self.assertNotIn('private-persona', output.getvalue())
        self.assertNotIn('private-token', output.getvalue())


class AuthenticationTests(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_bearer_tokens_are_rejected(self):
        verifier = StaticClient('agent', {'memory'}, hashlib.sha256(b'valid').hexdigest())
        for token in ('', 'invalid', 'valid '):
            self.assertIsNone(await verifier.verify_token(token))
        accepted = await verifier.verify_token('valid')
        self.assertEqual(accepted.client_id, 'agent')
        self.assertEqual(accepted.scopes, ['memory'])
