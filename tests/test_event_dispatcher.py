# Copyright 2016, 2018, Optimizely
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
# http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock
import json
import threading
import time
import unittest
from requests import exceptions as request_exception
from urllib3.util.retry import Retry

from optimizely import event_builder
from optimizely import event_dispatcher
from optimizely.helpers.enums import EventDispatchConfig


class EventDispatcherTest(unittest.TestCase):
    def test_dispatch_event__get_request(self):
        """ Test that dispatch event fires off requests call with provided URL and params. """

        url = 'https://www.optimizely.com'
        params = {'a': '111001', 'n': 'test_event', 'g': '111028', 'u': 'oeutest_user'}
        event = event_builder.Event(url, params)

        with mock.patch('requests.Session.get') as mock_request_get:
            event_dispatcher.EventDispatcher.dispatch_event(event)

        mock_request_get.assert_called_once_with(url, params=params, timeout=EventDispatchConfig.REQUEST_TIMEOUT)

    def test_dispatch_event__post_request(self):
        """ Test that dispatch event fires off requests call with provided URL, params, HTTP verb and headers. """

        url = 'https://www.optimizely.com'
        params = {
            'accountId': '111001',
            'eventName': 'test_event',
            'eventEntityId': '111028',
            'visitorId': 'oeutest_user',
        }
        event = event_builder.Event(url, params, http_verb='POST', headers={'Content-Type': 'application/json'})

        with mock.patch('requests.Session.post') as mock_request_post:
            event_dispatcher.EventDispatcher.dispatch_event(event)

        mock_request_post.assert_called_once_with(
            url,
            data=json.dumps(params),
            headers={'Content-Type': 'application/json'},
            timeout=EventDispatchConfig.REQUEST_TIMEOUT,
        )

    def _start_event_server(self, responses):
        """ Start a local HTTP server that answers successive POSTs with the given (status, delay in seconds)
        pairs, repeating the last pair once they run out. Returns the events URL and the list of request
        paths the server received. A real server keeps the test independent of urllib3 internals. """
        received = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
                status, delay = responses[min(len(received), len(responses) - 1)]
                received.append(self.path)
                time.sleep(delay)
                self.send_response(status)
                self.send_header('Content-Length', '0')
                self.end_headers()

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        return f'http://127.0.0.1:{server.server_port}/events', received

    def test_dispatch_event__retries_post_after_service_unavailable(self):
        """ Test that a POST that gets a 503 is sent again, and no error is logged once it succeeds. """

        url, received = self._start_event_server([(503, 0), (200, 0)])
        event = event_builder.Event(url, {'eventName': 'test_event'}, http_verb='POST')

        with mock.patch('logging.error') as mock_log_error:
            event_dispatcher.EventDispatcher.dispatch_event(event)

        self.assertEqual(['/events', '/events'], received)
        mock_log_error.assert_not_called()

    def test_dispatch_event__does_not_retry_post_after_read_timeout(self):
        """ Test that a POST that times out waiting for a response is sent only once, because the server
        may already have accepted it. """

        url, received = self._start_event_server([(200, 0.5)])
        event = event_builder.Event(url, {'eventName': 'test_event'}, http_verb='POST')

        with mock.patch.object(EventDispatchConfig, 'REQUEST_TIMEOUT', 0.1), \
                mock.patch('logging.error') as mock_log_error:
            event_dispatcher.EventDispatcher.dispatch_event(event)

        self.assertEqual(['/events'], received)
        mock_log_error.assert_called_once()
        self.assertIn('Read timed out', mock_log_error.call_args[0][0])

    def test_dispatch_event__opts_only_post_into_post_retries(self):
        """ Test that POST is retried on 5xx but not on read errors, and GET keeps the default retry policy. """

        post_event = event_builder.Event('https://www.optimizely.com', {}, http_verb='POST')
        get_event = event_builder.Event('https://www.optimizely.com', {})

        with mock.patch('optimizely.event_dispatcher.create_retry_session') as mock_create, \
                mock.patch('logging.error'):
            event_dispatcher.EventDispatcher.dispatch_event(post_event)
            event_dispatcher.EventDispatcher.dispatch_event(get_event)

        post_kwargs, get_kwargs = (c.kwargs for c in mock_create.call_args_list)
        self.assertEqual(Retry.DEFAULT_ALLOWED_METHODS | {'POST'}, post_kwargs['allowed_methods'])
        self.assertIs(False, post_kwargs['read'])
        self.assertEqual(Retry.DEFAULT_ALLOWED_METHODS, get_kwargs['allowed_methods'])
        self.assertIsNone(get_kwargs['read'])

    def test_dispatch_event__handle_request_exception(self):
        """ Test that dispatch event handles exceptions and logs error. """

        url = 'https://www.optimizely.com'
        params = {
            'accountId': '111001',
            'eventName': 'test_event',
            'eventEntityId': '111028',
            'visitorId': 'oeutest_user',
        }
        event = event_builder.Event(url, params, http_verb='POST', headers={'Content-Type': 'application/json'})

        with mock.patch(
            'requests.Session.post', side_effect=request_exception.RequestException('Failed Request'),
        ) as mock_request_post, mock.patch('logging.error') as mock_log_error:
            event_dispatcher.EventDispatcher.dispatch_event(event)

        mock_request_post.assert_called_once_with(
            url,
            data=json.dumps(params),
            headers={'Content-Type': 'application/json'},
            timeout=EventDispatchConfig.REQUEST_TIMEOUT,
        )
        mock_log_error.assert_called_once_with('Dispatch event failed. Error: Failed Request')
