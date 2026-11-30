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

from io import BytesIO
from unittest import mock
import json
import unittest
from requests import exceptions as request_exception
from urllib3.response import HTTPResponse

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

    def test_dispatch_event__retries_post_after_service_unavailable(self):
        event = event_builder.Event(
            'http://localhost/events', {'eventName': 'test_event'}, http_verb='POST',
        )

        with mock.patch(
            'urllib3.connectionpool.HTTPConnectionPool._make_request',
            side_effect=[
                HTTPResponse(status=503, body=BytesIO(), preload_content=False),
                HTTPResponse(status=200, body=BytesIO(), preload_content=False),
            ],
        ) as mock_request, mock.patch('logging.error') as mock_log_error:
            event_dispatcher.EventDispatcher.dispatch_event(event)

        self.assertEqual(mock_request.call_count, 2)
        mock_log_error.assert_not_called()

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
