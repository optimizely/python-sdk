# Copyright 2025-2026, Optimizely
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
# http://www.apache.org/licenses/LICENSE-2.0

# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
import unittest
import json
from unittest.mock import MagicMock, patch, call
from optimizely.cmab.cmab_client import (
    DefaultCmabClient,
    CmabRetryConfig,
    DEFAULT_PREDICTION_ENDPOINT,
    EU_PREDICTION_ENDPOINT,
    get_cmab_prediction_endpoint,
    is_supported_cmab_region,
)
from requests.exceptions import RequestException
from optimizely.helpers.enums import Errors
from optimizely.exceptions import CmabFetchError, CmabInvalidResponseError


class TestDefaultCmabClient(unittest.TestCase):
    def setUp(self):
        self.mock_http_client = MagicMock()
        self.mock_logger = MagicMock()
        self.retry_config = CmabRetryConfig(max_retries=3, initial_backoff=0.01, max_backoff=1, backoff_multiplier=2)
        self.client = DefaultCmabClient(
            http_client=self.mock_http_client,
            logger=self.mock_logger,
            retry_config=None
        )
        self.rule_id = 'test_rule'
        self.user_id = 'user123'
        self.attributes = {'attr1': 'value1', 'attr2': 'value2'}
        self.cmab_uuid = 'uuid-1234'
        self.expected_url = f"https://prediction.cmab.optimizely.com/predict/{self.rule_id}"
        self.expected_body = {
            "instances": [{
                "visitorId": self.user_id,
                "experimentId": self.rule_id,
                "attributes": [
                    {"id": "attr1", "value": "value1", "type": "custom_attribute"},
                    {"id": "attr2", "value": "value2", "type": "custom_attribute"}
                ],
                "cmabUUID": self.cmab_uuid,
            }]
        }
        self.expected_headers = {'Content-Type': 'application/json'}

    def test_fetch_decision_returns_success_no_retry(self):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            'predictions': [{'variation_id': 'abc123'}]
        }
        self.mock_http_client.post.return_value = mock_response
        result = self.client.fetch_decision(self.rule_id, self.user_id, self.attributes, self.cmab_uuid)
        self.assertEqual(result, 'abc123')
        self.mock_http_client.post.assert_called_once_with(
            self.expected_url,
            data=json.dumps(self.expected_body),
            headers=self.expected_headers,
            timeout=10.0
        )

    def test_fetch_decision_returns_http_exception_no_retry(self):
        self.mock_http_client.post.side_effect = RequestException('Connection error')

        with self.assertRaises(CmabFetchError) as context:
            self.client.fetch_decision(self.rule_id, self.user_id, self.attributes, self.cmab_uuid)

        self.mock_http_client.post.assert_called_once()
        self.mock_logger.error.assert_called_with(Errors.CMAB_FETCH_FAILED.format('Connection error'))
        self.assertIn('Connection error', str(context.exception))

    def test_fetch_decision_returns_non_2xx_status_no_retry(self):
        mock_response = MagicMock()
        mock_response.status_code = 500
        self.mock_http_client.post.return_value = mock_response

        with self.assertRaises(CmabFetchError) as context:
            self.client.fetch_decision(self.rule_id, self.user_id, self.attributes, self.cmab_uuid)

        self.mock_http_client.post.assert_called_once_with(
            self.expected_url,
            data=json.dumps(self.expected_body),
            headers=self.expected_headers,
            timeout=10.0
        )
        self.mock_logger.error.assert_called_with(Errors.CMAB_FETCH_FAILED.format(str(mock_response.status_code)))
        self.assertIn(str(mock_response.status_code), str(context.exception))

    def test_fetch_decision_returns_invalid_json_no_retry(self):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.side_effect = json.JSONDecodeError("Expecting value", "", 0)
        self.mock_http_client.post.return_value = mock_response

        with self.assertRaises(CmabInvalidResponseError) as context:
            self.client.fetch_decision(self.rule_id, self.user_id, self.attributes, self.cmab_uuid)

        self.mock_http_client.post.assert_called_once_with(
            self.expected_url,
            data=json.dumps(self.expected_body),
            headers=self.expected_headers,
            timeout=10.0
        )
        self.mock_logger.error.assert_called_with(Errors.INVALID_CMAB_FETCH_RESPONSE)
        self.assertIn(Errors.INVALID_CMAB_FETCH_RESPONSE, str(context.exception))

    def test_fetch_decision_returns_invalid_response_structure_no_retry(self):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {'no_predictions': []}
        self.mock_http_client.post.return_value = mock_response

        with self.assertRaises(CmabInvalidResponseError) as context:
            self.client.fetch_decision(self.rule_id, self.user_id, self.attributes, self.cmab_uuid)

        self.mock_http_client.post.assert_called_once_with(
            self.expected_url,
            data=json.dumps(self.expected_body),
            headers=self.expected_headers,
            timeout=10.0
        )
        self.mock_logger.error.assert_called_with(Errors.INVALID_CMAB_FETCH_RESPONSE)
        self.assertIn(Errors.INVALID_CMAB_FETCH_RESPONSE, str(context.exception))

    @patch('time.sleep', return_value=None)
    def test_fetch_decision_returns_success_with_retry_on_first_try(self, mock_sleep):
        # Create client with retry
        client_with_retry = DefaultCmabClient(
            http_client=self.mock_http_client,
            logger=self.mock_logger,
            retry_config=self.retry_config
        )

        # Mock successful response
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            'predictions': [{'variation_id': 'abc123'}]
        }
        self.mock_http_client.post.return_value = mock_response

        result = client_with_retry.fetch_decision(self.rule_id, self.user_id, self.attributes, self.cmab_uuid)

        # Verify result and request parameters
        self.assertEqual(result, 'abc123')
        self.mock_http_client.post.assert_called_once_with(
            self.expected_url,
            data=json.dumps(self.expected_body),
            headers=self.expected_headers,
            timeout=10.0
        )
        self.assertEqual(self.mock_http_client.post.call_count, 1)
        mock_sleep.assert_not_called()

    @patch('time.sleep', return_value=None)
    def test_fetch_decision_returns_success_with_retry_on_third_try(self, mock_sleep):
        client_with_retry = DefaultCmabClient(
            http_client=self.mock_http_client,
            logger=self.mock_logger,
            retry_config=self.retry_config
        )

        # Create failure and success responses
        failure_response = MagicMock()
        failure_response.status_code = 500

        success_response = MagicMock()
        success_response.status_code = 200
        success_response.json.return_value = {
            'predictions': [{'variation_id': 'xyz456'}]
        }

        # First two calls fail, third succeeds
        self.mock_http_client.post.side_effect = [
            failure_response,
            failure_response,
            success_response
        ]

        result = client_with_retry.fetch_decision(self.rule_id, self.user_id, self.attributes, self.cmab_uuid)

        self.assertEqual(result, 'xyz456')
        self.assertEqual(self.mock_http_client.post.call_count, 3)

        # Verify all HTTP calls used correct parameters
        self.mock_http_client.post.assert_called_with(
            self.expected_url,
            data=json.dumps(self.expected_body),
            headers=self.expected_headers,
            timeout=10.0
        )

        # Verify retry logging
        self.mock_logger.info.assert_has_calls([
            call("Retrying CMAB request (attempt: 1) after 0.01 seconds..."),
            call("Retrying CMAB request (attempt: 2) after 0.02 seconds...")
        ])

        # Verify sleep was called with correct backoff times
        mock_sleep.assert_has_calls([
            call(0.01),
            call(0.02)
        ])

    @patch('time.sleep', return_value=None)
    def test_fetch_decision_exhausts_all_retry_attempts(self, mock_sleep):
        client_with_retry = DefaultCmabClient(
            http_client=self.mock_http_client,
            logger=self.mock_logger,
            retry_config=self.retry_config
        )

        # Create failure response
        failure_response = MagicMock()
        failure_response.status_code = 500

        # All attempts fail
        self.mock_http_client.post.return_value = failure_response

        with self.assertRaises(CmabFetchError):
            client_with_retry.fetch_decision(self.rule_id, self.user_id, self.attributes, self.cmab_uuid)

        # Verify all attempts were made (1 initial + 3 retries)
        self.assertEqual(self.mock_http_client.post.call_count, 4)

        # Verify retry logging
        self.mock_logger.info.assert_has_calls([
            call("Retrying CMAB request (attempt: 1) after 0.01 seconds..."),
            call("Retrying CMAB request (attempt: 2) after 0.02 seconds..."),
            call("Retrying CMAB request (attempt: 3) after 0.08 seconds...")
        ])

        # Verify sleep was called for each retry
        mock_sleep.assert_has_calls([
            call(0.01),
            call(0.02),
            call(0.08)
        ])

        # Verify final error
        self.mock_logger.error.assert_called_with(
            Errors.CMAB_FETCH_FAILED.format('Exhausted all retries for CMAB request.')
        )

    def test_custom_prediction_endpoint(self):
        """Test that custom prediction endpoint is used correctly."""
        custom_endpoint = "https://custom.endpoint.com/predict/{}"
        client = DefaultCmabClient(
            http_client=self.mock_http_client,
            logger=self.mock_logger,
            prediction_endpoint=custom_endpoint
        )

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            'predictions': [{'variation_id': 'abc123'}]
        }
        self.mock_http_client.post.return_value = mock_response

        result = client.fetch_decision(self.rule_id, self.user_id, self.attributes, self.cmab_uuid)

        self.assertEqual(result, 'abc123')
        expected_custom_url = custom_endpoint.format(self.rule_id)
        self.mock_http_client.post.assert_called_once_with(
            expected_custom_url,
            data=json.dumps(self.expected_body),
            headers=self.expected_headers,
            timeout=10.0
        )

    def test_default_prediction_endpoint(self):
        """Test that default prediction endpoint is used when none is provided."""
        client = DefaultCmabClient(
            http_client=self.mock_http_client,
            logger=self.mock_logger
        )

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            'predictions': [{'variation_id': 'def456'}]
        }
        self.mock_http_client.post.return_value = mock_response

        result = client.fetch_decision(self.rule_id, self.user_id, self.attributes, self.cmab_uuid)

        self.assertEqual(result, 'def456')
        # Should use the default production endpoint
        self.mock_http_client.post.assert_called_once_with(
            self.expected_url,
            data=json.dumps(self.expected_body),
            headers=self.expected_headers,
            timeout=10.0
        )

    def test_empty_prediction_endpoint_uses_default(self):
        """Test that empty string prediction endpoint falls back to default."""
        client = DefaultCmabClient(
            http_client=self.mock_http_client,
            logger=self.mock_logger,
            prediction_endpoint=""
        )

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            'predictions': [{'variation_id': 'ghi789'}]
        }
        self.mock_http_client.post.return_value = mock_response

        result = client.fetch_decision(self.rule_id, self.user_id, self.attributes, self.cmab_uuid)

        self.assertEqual(result, 'ghi789')
        # Should use the default production endpoint when empty string is provided
        self.mock_http_client.post.assert_called_once_with(
            self.expected_url,
            data=json.dumps(self.expected_body),
            headers=self.expected_headers,
            timeout=10.0
        )

    def _mock_success_response(self):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {'predictions': [{'variation_id': 'abc123'}]}
        self.mock_http_client.post.return_value = mock_response

    def _assert_posted_to(self, expected_url):
        self.mock_http_client.post.assert_called_once_with(
            expected_url,
            data=json.dumps(self.expected_body),
            headers=self.expected_headers,
            timeout=10.0
        )

    def test_prediction_endpoint_is_none_when_not_supplied(self):
        client_without_endpoint = DefaultCmabClient(http_client=self.mock_http_client)
        client_with_empty_endpoint = DefaultCmabClient(http_client=self.mock_http_client, prediction_endpoint='')

        self.assertIsNone(client_without_endpoint.prediction_endpoint)
        self.assertIsNone(client_with_empty_endpoint.prediction_endpoint)

    def test_fetch_decision_uses_us_endpoint_by_default(self):
        self._mock_success_response()

        result = self.client.fetch_decision(self.rule_id, self.user_id, self.attributes, self.cmab_uuid)

        self.assertEqual(result, 'abc123')
        self._assert_posted_to(DEFAULT_PREDICTION_ENDPOINT.format(self.rule_id))

    def test_fetch_decision_uses_us_endpoint_for_us_region(self):
        self._mock_success_response()

        self.client.fetch_decision(self.rule_id, self.user_id, self.attributes, self.cmab_uuid, region='US')

        self._assert_posted_to(f"https://prediction.cmab.optimizely.com/predict/{self.rule_id}")

    def test_fetch_decision_uses_eu_endpoint_for_eu_region(self):
        self._mock_success_response()

        result = self.client.fetch_decision(self.rule_id, self.user_id, self.attributes, self.cmab_uuid, region='EU')

        self.assertEqual(result, 'abc123')
        self._assert_posted_to(f"https://eu.prediction.cmab.optimizely.com/predict/{self.rule_id}")

    def test_fetch_decision_region_is_case_insensitive(self):
        self._mock_success_response()

        self.client.fetch_decision(self.rule_id, self.user_id, self.attributes, self.cmab_uuid, region='eu')

        self._assert_posted_to(f"https://eu.prediction.cmab.optimizely.com/predict/{self.rule_id}")

    @patch('time.sleep', return_value=None)
    def test_fetch_decision_uses_eu_endpoint_on_every_retry(self, mock_sleep):
        client_with_retry = DefaultCmabClient(
            http_client=self.mock_http_client,
            logger=self.mock_logger,
            retry_config=self.retry_config
        )

        failure_response = MagicMock()
        failure_response.status_code = 500

        success_response = MagicMock()
        success_response.status_code = 200
        success_response.json.return_value = {
            'predictions': [{'variation_id': 'xyz456'}]
        }

        self.mock_http_client.post.side_effect = [
            failure_response,
            success_response
        ]

        result = client_with_retry.fetch_decision(
            self.rule_id, self.user_id, self.attributes, self.cmab_uuid, region='EU'
        )

        self.assertEqual(result, 'xyz456')
        self.assertEqual(self.mock_http_client.post.call_count, 2)
        expected_call = call(
            f"https://eu.prediction.cmab.optimizely.com/predict/{self.rule_id}",
            data=json.dumps(self.expected_body),
            headers=self.expected_headers,
            timeout=10.0
        )
        self.assertEqual(self.mock_http_client.post.call_args_list, [expected_call, expected_call])
        self.mock_logger.info.assert_has_calls([
            call("Retrying CMAB request (attempt: 1) after 0.01 seconds...")
        ])
        mock_sleep.assert_called_once_with(0.01)

    def test_fetch_decision_unsupported_region_falls_back_to_default_endpoint(self):
        self._mock_success_response()

        self.client.fetch_decision(self.rule_id, self.user_id, self.attributes, self.cmab_uuid, region='AP')

        self._assert_posted_to(DEFAULT_PREDICTION_ENDPOINT.format(self.rule_id))

    def test_custom_prediction_endpoint_used_regardless_of_region(self):
        custom_endpoint = "https://custom.endpoint.com/predict/{}"
        client = DefaultCmabClient(
            http_client=self.mock_http_client,
            logger=self.mock_logger,
            prediction_endpoint=custom_endpoint
        )

        for region in ['US', 'EU', 'eu', 'AP']:
            self.mock_http_client.reset_mock()
            self._mock_success_response()

            client.fetch_decision(self.rule_id, self.user_id, self.attributes, self.cmab_uuid, region=region)

            self._assert_posted_to(custom_endpoint.format(self.rule_id))

    def test_get_cmab_prediction_endpoint(self):
        self.assertEqual(DEFAULT_PREDICTION_ENDPOINT, get_cmab_prediction_endpoint('US'))
        self.assertEqual(DEFAULT_PREDICTION_ENDPOINT, get_cmab_prediction_endpoint('us'))
        self.assertEqual(DEFAULT_PREDICTION_ENDPOINT, get_cmab_prediction_endpoint(None))
        self.assertEqual(DEFAULT_PREDICTION_ENDPOINT, get_cmab_prediction_endpoint(''))
        self.assertEqual(EU_PREDICTION_ENDPOINT, get_cmab_prediction_endpoint('EU'))
        self.assertEqual(EU_PREDICTION_ENDPOINT, get_cmab_prediction_endpoint('eu'))
        self.assertIsNone(get_cmab_prediction_endpoint('AP'))

    def test_is_supported_cmab_region(self):
        for region in ['US', 'us', 'EU', 'eu', None, '']:
            self.assertTrue(is_supported_cmab_region(region), region)
        for region in ['AP', 'JP', 'unknown']:
            self.assertFalse(is_supported_cmab_region(region), region)
