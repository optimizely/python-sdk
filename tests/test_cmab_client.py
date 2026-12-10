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
    CMAB_PREDICTION_ENDPOINTS,
    DEFAULT_CMAB_REGION,
    DEFAULT_PREDICTION_ENDPOINT,
    EU_PREDICTION_ENDPOINT,
    CmabRetryConfig,
    DefaultCmabClient,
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

    def _mock_success_response(self, variation_id='abc123'):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            'predictions': [{'variation_id': variation_id}]
        }
        return mock_response

    def test_client_without_custom_endpoint_has_no_prediction_endpoint(self):
        """Test that prediction_endpoint is None when no custom endpoint is supplied."""
        client = DefaultCmabClient(http_client=self.mock_http_client, logger=self.mock_logger)

        self.assertIsNone(client.prediction_endpoint)

    def test_client_with_empty_custom_endpoint_has_no_prediction_endpoint(self):
        """Test that an empty custom endpoint is treated as not supplied."""
        client = DefaultCmabClient(
            http_client=self.mock_http_client,
            logger=self.mock_logger,
            prediction_endpoint=""
        )

        self.assertIsNone(client.prediction_endpoint)

    def test_client_with_custom_endpoint_stores_prediction_endpoint(self):
        """Test that a custom endpoint is stored on the client."""
        custom_endpoint = "https://custom.endpoint.com/predict/{}"
        client = DefaultCmabClient(
            http_client=self.mock_http_client,
            logger=self.mock_logger,
            prediction_endpoint=custom_endpoint
        )

        self.assertEqual(custom_endpoint, client.prediction_endpoint)

    def test_fetch_decision_without_region_uses_us_endpoint(self):
        """Test that the US endpoint is used when no region is given."""
        self.mock_http_client.post.return_value = self._mock_success_response()

        result = self.client.fetch_decision(self.rule_id, self.user_id, self.attributes, self.cmab_uuid)

        self.assertEqual('abc123', result)
        self.assertIsNone(self.client.prediction_endpoint)
        self.mock_http_client.post.assert_called_once_with(
            f"https://prediction.cmab.optimizely.com/predict/{self.rule_id}",
            data=json.dumps(self.expected_body),
            headers=self.expected_headers,
            timeout=10.0
        )

    def test_fetch_decision_with_eu_region_uses_eu_endpoint(self):
        """Test that the EU endpoint is used for the EU region regardless of case."""
        for region in ['EU', 'eu', 'Eu']:
            with self.subTest(region=region):
                self.mock_http_client.reset_mock()
                self.mock_http_client.post.return_value = self._mock_success_response()

                result = self.client.fetch_decision(
                    self.rule_id, self.user_id, self.attributes, self.cmab_uuid, region=region
                )

                self.assertEqual('abc123', result)
                self.mock_http_client.post.assert_called_once_with(
                    f"https://eu.prediction.cmab.optimizely.com/predict/{self.rule_id}",
                    data=json.dumps(self.expected_body),
                    headers=self.expected_headers,
                    timeout=10.0
                )

    def test_fetch_decision_with_us_region_uses_us_endpoint(self):
        """Test that the US endpoint is used for the US region regardless of case."""
        for region in ['US', 'us']:
            with self.subTest(region=region):
                self.mock_http_client.reset_mock()
                self.mock_http_client.post.return_value = self._mock_success_response()

                self.client.fetch_decision(
                    self.rule_id, self.user_id, self.attributes, self.cmab_uuid, region=region
                )

                self.mock_http_client.post.assert_called_once_with(
                    self.expected_url,
                    data=json.dumps(self.expected_body),
                    headers=self.expected_headers,
                    timeout=10.0
                )

    def test_fetch_decision_with_unknown_region_falls_back_to_default_endpoint(self):
        """Test that an unknown region falls back to the default endpoint."""
        for region in ['AP', 'eu-west', '']:
            with self.subTest(region=region):
                self.mock_http_client.reset_mock()
                self.mock_http_client.post.return_value = self._mock_success_response()

                self.client.fetch_decision(
                    self.rule_id, self.user_id, self.attributes, self.cmab_uuid, region=region
                )

                self.mock_http_client.post.assert_called_once_with(
                    self.expected_url,
                    data=json.dumps(self.expected_body),
                    headers=self.expected_headers,
                    timeout=10.0
                )

    def test_fetch_decision_custom_endpoint_overrides_region_endpoint(self):
        """Test that a custom endpoint is used instead of the region endpoint."""
        custom_endpoint = "https://custom.endpoint.com/predict/{}"
        client = DefaultCmabClient(
            http_client=self.mock_http_client,
            logger=self.mock_logger,
            prediction_endpoint=custom_endpoint
        )

        for region in ['EU', 'US', 'AP']:
            with self.subTest(region=region):
                self.mock_http_client.reset_mock()
                self.mock_http_client.post.return_value = self._mock_success_response()

                client.fetch_decision(self.rule_id, self.user_id, self.attributes, self.cmab_uuid, region=region)

                self.mock_http_client.post.assert_called_once_with(
                    custom_endpoint.format(self.rule_id),
                    data=json.dumps(self.expected_body),
                    headers=self.expected_headers,
                    timeout=10.0
                )

    def test_fetch_decision_empty_custom_endpoint_uses_region_endpoint(self):
        """Test that an empty custom endpoint does not override the region endpoint."""
        client = DefaultCmabClient(
            http_client=self.mock_http_client,
            logger=self.mock_logger,
            prediction_endpoint=""
        )
        self.mock_http_client.post.return_value = self._mock_success_response()

        client.fetch_decision(self.rule_id, self.user_id, self.attributes, self.cmab_uuid, region='EU')

        self.mock_http_client.post.assert_called_once_with(
            f"https://eu.prediction.cmab.optimizely.com/predict/{self.rule_id}",
            data=json.dumps(self.expected_body),
            headers=self.expected_headers,
            timeout=10.0
        )

    def test_fetch_decision_with_eu_region_and_custom_timeout(self):
        """Test that region and timeout can be passed together."""
        self.mock_http_client.post.return_value = self._mock_success_response()

        self.client.fetch_decision(
            self.rule_id, self.user_id, self.attributes, self.cmab_uuid, timeout=2.5, region='EU'
        )

        self.mock_http_client.post.assert_called_once_with(
            f"https://eu.prediction.cmab.optimizely.com/predict/{self.rule_id}",
            data=json.dumps(self.expected_body),
            headers=self.expected_headers,
            timeout=2.5
        )

    @patch('time.sleep', return_value=None)
    def test_fetch_decision_with_eu_region_retries_against_eu_endpoint(self, mock_sleep):
        """Test that every retry attempt targets the EU endpoint."""
        client_with_retry = DefaultCmabClient(
            http_client=self.mock_http_client,
            logger=self.mock_logger,
            retry_config=self.retry_config
        )
        failure_response = MagicMock()
        failure_response.status_code = 500
        self.mock_http_client.post.side_effect = [failure_response, self._mock_success_response('xyz456')]

        result = client_with_retry.fetch_decision(
            self.rule_id, self.user_id, self.attributes, self.cmab_uuid, region='EU'
        )

        self.assertEqual('xyz456', result)
        expected_call = call(
            f"https://eu.prediction.cmab.optimizely.com/predict/{self.rule_id}",
            data=json.dumps(self.expected_body),
            headers=self.expected_headers,
            timeout=10.0
        )
        self.assertEqual([expected_call, expected_call], self.mock_http_client.post.call_args_list)
        mock_sleep.assert_called_once_with(0.01)


class TestCmabPredictionEndpoints(unittest.TestCase):
    def test_endpoint_constants(self):
        self.assertEqual("https://prediction.cmab.optimizely.com/predict/{}", DEFAULT_PREDICTION_ENDPOINT)
        self.assertEqual("https://eu.prediction.cmab.optimizely.com/predict/{}", EU_PREDICTION_ENDPOINT)
        self.assertEqual('US', DEFAULT_CMAB_REGION)
        self.assertEqual(
            {'US': DEFAULT_PREDICTION_ENDPOINT, 'EU': EU_PREDICTION_ENDPOINT},
            CMAB_PREDICTION_ENDPOINTS
        )

    def test_get_cmab_prediction_endpoint_for_supported_regions(self):
        for region, expected in [
            ('US', DEFAULT_PREDICTION_ENDPOINT),
            ('us', DEFAULT_PREDICTION_ENDPOINT),
            ('EU', EU_PREDICTION_ENDPOINT),
            ('eu', EU_PREDICTION_ENDPOINT),
            ('eU', EU_PREDICTION_ENDPOINT),
        ]:
            with self.subTest(region=region):
                self.assertEqual(expected, get_cmab_prediction_endpoint(region))

    def test_get_cmab_prediction_endpoint_for_missing_region_returns_us_endpoint(self):
        self.assertEqual(DEFAULT_PREDICTION_ENDPOINT, get_cmab_prediction_endpoint(None))
        self.assertEqual(DEFAULT_PREDICTION_ENDPOINT, get_cmab_prediction_endpoint(''))

    def test_get_cmab_prediction_endpoint_for_unsupported_region_returns_none(self):
        for region in ['AP', 'APAC', 'eu-west', 'USA']:
            with self.subTest(region=region):
                self.assertIsNone(get_cmab_prediction_endpoint(region))

    def test_is_supported_cmab_region(self):
        for region in ['US', 'us', 'EU', 'eu', None, '']:
            with self.subTest(region=region):
                self.assertTrue(is_supported_cmab_region(region))

        for region in ['AP', 'APAC', 'eu-west', 'USA']:
            with self.subTest(region=region):
                self.assertFalse(is_supported_cmab_region(region))
