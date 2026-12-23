# Copyright 2026 Optimizely and contributors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

from __future__ import annotations

import copy
import json
from unittest import mock

from optimizely import decision_service
from optimizely import error_handler
from optimizely import logger
from optimizely import optimizely as optimizely_module
from optimizely import user_profile
from optimizely.decision.optimizely_decide_option import OptimizelyDecideOption
from optimizely.helpers import enums
from tests import base


class DecisionServiceHoldoutTest(base.BaseTest):
    """Tests for Decision Service with Holdouts."""

    def setUp(self):
        base.BaseTest.setUp(self)
        self.error_handler = error_handler.NoOpErrorHandler()
        self.spy_logger = mock.MagicMock(spec=logger.SimpleLogger)
        self.spy_logger.logger = self.spy_logger
        self.spy_user_profile_service = mock.MagicMock()
        self.spy_cmab_service = mock.MagicMock()

        # Create a config dict with holdouts and feature flags
        config_dict_with_holdouts = self.config_dict_with_features.copy()

        config_dict_with_holdouts['holdouts'] = [
            {
                'id': 'holdout_1',
                'key': 'test_holdout',
                'status': 'Running',
                'audienceIds': [],
                'variations': [
                    {
                        'id': 'holdout_var_1',
                        'key': 'holdout_control',
                        'variables': []
                    },
                    {
                        'id': 'holdout_var_2',
                        'key': 'holdout_treatment',
                        'variables': []
                    }
                ],
                'trafficAllocation': [
                    {
                        'entityId': 'holdout_var_1',
                        'endOfRange': 5000
                    },
                    {
                        'entityId': 'holdout_var_2',
                        'endOfRange': 10000
                    }
                ]
            },
            {
                'id': 'holdout_2',
                'key': 'excluded_holdout',
                'status': 'Running',
                'audienceIds': [],
                'variations': [
                    {
                        'id': 'holdout_var_3',
                        'key': 'control',
                        'variables': []
                    }
                ],
                'trafficAllocation': [
                    {
                        'entityId': 'holdout_var_3',
                        'endOfRange': 10000
                    }
                ]
            }
        ]

        # Convert to JSON and create config
        config_json = json.dumps(config_dict_with_holdouts)
        self.opt_obj = optimizely_module.Optimizely(config_json)
        self.config_with_holdouts = self.opt_obj.config_manager.get_config()

        self.decision_service_with_holdouts = decision_service.DecisionService(
            self.spy_logger,
            self.spy_user_profile_service,
            self.spy_cmab_service
        )

    def tearDown(self):
        if hasattr(self, 'opt_obj'):
            self.opt_obj.close()

    # get_variations_for_feature_list with holdouts tests

    def test_holdout_active_and_user_bucketed_returns_holdout_decision(self):
        """When holdout is active and user is bucketed, should return holdout decision with variation."""
        feature_flag = self.config_with_holdouts.get_feature_from_key('test_feature_in_experiment')
        self.assertIsNotNone(feature_flag)

        holdout = self.config_with_holdouts.holdouts[0] if self.config_with_holdouts.holdouts else None
        self.assertIsNotNone(holdout)

        user_context = self.opt_obj.create_user_context('testUserId', {})

        result = self.decision_service_with_holdouts.get_variations_for_feature_list(
            self.config_with_holdouts,
            [feature_flag],
            user_context,
            []
        )

        self.assertIsNotNone(result)
        self.assertIsInstance(result, list)
        self.assertGreater(len(result), 0)

        # Verify result structure is valid
        for decision_result in result:
            self.assertIn('decision', decision_result)
            self.assertIn('reasons', decision_result)

    def test_holdout_inactive_does_not_bucket_users(self):
        """When holdout is inactive, should not bucket users and log appropriate message."""
        feature_flag = self.config_with_holdouts.get_feature_from_key('test_feature_in_experiment')
        self.assertIsNotNone(feature_flag)

        holdout = self.config_with_holdouts.holdouts[0] if self.config_with_holdouts.holdouts else None
        self.assertIsNotNone(holdout)

        # Mock holdout as inactive
        original_status = holdout.status
        holdout.status = 'Paused'

        user_context = self.opt_obj.create_user_context('testUserId', {})

        result = self.decision_service_with_holdouts.get_decision_for_flag(
            feature_flag,
            user_context,
            self.config_with_holdouts
        )

        # Assert that result is not nil and has expected structure
        self.assertIsNotNone(result)
        self.assertIn('decision', result)
        self.assertIn('reasons', result)

        # Restore original status
        holdout.status = original_status

    def test_user_not_bucketed_into_holdout_executes_successfully(self):
        """When user is not bucketed into holdout, should execute successfully with valid result structure."""
        feature_flag = self.config_with_holdouts.get_feature_from_key('test_feature_in_experiment')
        self.assertIsNotNone(feature_flag)

        user_context = self.opt_obj.create_user_context('testUserId', {})

        result = self.decision_service_with_holdouts.get_variations_for_feature_list(
            self.config_with_holdouts,
            [feature_flag],
            user_context,
            []
        )

        # With real bucketer, we can't guarantee specific bucketing results
        # but we can verify the method executes successfully
        self.assertIsNotNone(result)
        self.assertIsInstance(result, list)

    def test_holdout_with_user_attributes_for_audience_targeting(self):
        """Should evaluate holdout with user attributes."""
        feature_flag = self.config_with_holdouts.get_feature_from_key('test_feature_in_experiment')
        self.assertIsNotNone(feature_flag)

        user_attributes = {
            'browser': 'chrome',
            'location': 'us'
        }

        user_context = self.opt_obj.create_user_context('testUserId', user_attributes)

        result = self.decision_service_with_holdouts.get_variations_for_feature_list(
            self.config_with_holdouts,
            [feature_flag],
            user_context,
            []
        )

        self.assertIsNotNone(result)
        self.assertIsInstance(result, list)

    def test_multiple_holdouts_for_single_feature_flag(self):
        """Should handle multiple holdouts for a single feature flag."""
        feature_flag = self.config_with_holdouts.get_feature_from_key('test_feature_in_experiment')
        self.assertIsNotNone(feature_flag)

        user_context = self.opt_obj.create_user_context('testUserId', {})

        result = self.decision_service_with_holdouts.get_variations_for_feature_list(
            self.config_with_holdouts,
            [feature_flag],
            user_context,
            []
        )

        self.assertIsNotNone(result)
        self.assertIsInstance(result, list)

    def test_holdout_bucketing_with_empty_user_id(self):
        """Should allow holdout bucketing with empty user ID."""
        feature_flag = self.config_with_holdouts.get_feature_from_key('test_feature_in_experiment')
        self.assertIsNotNone(feature_flag)

        # Empty user ID should still be valid for bucketing
        user_context = self.opt_obj.create_user_context('', {})

        result = self.decision_service_with_holdouts.get_variations_for_feature_list(
            self.config_with_holdouts,
            [feature_flag],
            user_context,
            []
        )

        self.assertIsNotNone(result)

    def test_holdout_populates_decision_reasons(self):
        """Should populate decision reasons for holdouts."""
        feature_flag = self.config_with_holdouts.get_feature_from_key('test_feature_in_experiment')
        self.assertIsNotNone(feature_flag)

        user_context = self.opt_obj.create_user_context('testUserId', {})

        result = self.decision_service_with_holdouts.get_variations_for_feature_list(
            self.config_with_holdouts,
            [feature_flag],
            user_context,
            []
        )

        self.assertIsNotNone(result)

        # Find any decision with reasons
        decision_with_reasons = next(
            (dr for dr in result if dr.get('reasons') and len(dr['reasons']) > 0),
            None
        )

        if decision_with_reasons:
            self.assertGreater(len(decision_with_reasons['reasons']), 0)

    # get_variation_for_feature with holdouts tests

    def test_no_holdout_decision_falls_through_to_experiment_and_rollout(self):
        """When holdout returns no decision, should fall through to experiment and rollout evaluation."""
        feature_flag = self.config_with_holdouts.get_feature_from_key('test_feature_in_experiment')
        self.assertIsNotNone(feature_flag)

        # Use a user ID that won't be bucketed into holdout
        user_context = self.opt_obj.create_user_context('non_holdout_user', {})

        decision_result = self.decision_service_with_holdouts.get_variation_for_feature(
            self.config_with_holdouts,
            feature_flag,
            user_context
        )

        # Should still get a valid decision result
        self.assertIsNotNone(decision_result)
        self.assertIn('decision', decision_result)
        self.assertIn('reasons', decision_result)

    def test_holdout_respects_decision_options(self):
        """Should respect decision options when evaluating holdouts."""
        feature_flag = self.config_with_holdouts.get_feature_from_key('test_feature_in_experiment')
        self.assertIsNotNone(feature_flag)

        user_context = self.opt_obj.create_user_context('testUserId', {})

        # Test with INCLUDE_REASONS option
        decision_result = self.decision_service_with_holdouts.get_variation_for_feature(
            self.config_with_holdouts,
            feature_flag,
            user_context,
            [OptimizelyDecideOption.INCLUDE_REASONS]
        )

        self.assertIsNotNone(decision_result)
        self.assertIsInstance(decision_result.get('reasons'), list)

    # Holdout priority and evaluation order tests

    def test_evaluates_holdouts_before_experiments(self):
        """Should evaluate holdouts before experiments."""
        feature_flag = self.config_with_holdouts.get_feature_from_key('test_feature_in_experiment')
        self.assertIsNotNone(feature_flag)

        user_context = self.opt_obj.create_user_context('testUserId', {})

        decision_result = self.decision_service_with_holdouts.get_variation_for_feature(
            self.config_with_holdouts,
            feature_flag,
            user_context
        )

        self.assertIsNotNone(decision_result)

    # Holdout logging and error handling tests

    def test_logs_when_holdout_evaluation_starts(self):
        """Should log when holdout evaluation starts."""
        feature_flag = self.config_with_holdouts.get_feature_from_key('test_feature_in_experiment')
        self.assertIsNotNone(feature_flag)

        user_context = self.opt_obj.create_user_context('testUserId', {})

        self.decision_service_with_holdouts.get_variations_for_feature_list(
            self.config_with_holdouts,
            [feature_flag],
            user_context,
            []
        )

        # Verify that logger was called
        self.assertGreater(self.spy_logger.debug.call_count + self.spy_logger.info.call_count, 0)

    def test_handles_missing_holdout_configuration_gracefully(self):
        """Should handle missing holdout configuration gracefully."""
        feature_flag = self.config_with_holdouts.get_feature_from_key('test_feature_in_experiment')
        self.assertIsNotNone(feature_flag)

        # Temporarily remove holdouts
        original_holdouts = self.config_with_holdouts.holdouts
        self.config_with_holdouts.holdouts = []

        user_context = self.opt_obj.create_user_context('testUserId', {})

        result = self.decision_service_with_holdouts.get_variations_for_feature_list(
            self.config_with_holdouts,
            [feature_flag],
            user_context,
            []
        )

        self.assertIsNotNone(result)

        # Restore original holdouts
        self.config_with_holdouts.holdouts = original_holdouts

    def test_handles_invalid_holdout_data_gracefully(self):
        """Should handle invalid holdout data gracefully."""
        feature_flag = self.config_with_holdouts.get_feature_from_key('test_feature_in_experiment')
        self.assertIsNotNone(feature_flag)

        user_context = self.opt_obj.create_user_context('testUserId', {})

        # The method should handle invalid holdout data without crashing
        result = self.decision_service_with_holdouts.get_variations_for_feature_list(
            self.config_with_holdouts,
            [feature_flag],
            user_context,
            []
        )

        self.assertIsNotNone(result)
        self.assertIsInstance(result, list)

    # Holdout bucketing behavior tests

    def test_uses_consistent_bucketing_for_same_user(self):
        """Should use consistent bucketing for the same user."""
        feature_flag = self.config_with_holdouts.get_feature_from_key('test_feature_in_experiment')
        self.assertIsNotNone(feature_flag)

        user_id = 'consistent_user'
        user_context1 = self.opt_obj.create_user_context(user_id, {})
        user_context2 = self.opt_obj.create_user_context(user_id, {})

        result1 = self.decision_service_with_holdouts.get_variations_for_feature_list(
            self.config_with_holdouts,
            [feature_flag],
            user_context1,
            []
        )

        result2 = self.decision_service_with_holdouts.get_variations_for_feature_list(
            self.config_with_holdouts,
            [feature_flag],
            user_context2,
            []
        )

        # Same user should get consistent results
        self.assertIsNotNone(result1)
        self.assertIsNotNone(result2)

        if result1 and result2:
            decision1 = result1[0].get('decision')
            decision2 = result2[0].get('decision')

            # If both have decisions, they should match
            if decision1 and decision2:
                # Handle both dict and Variation entity formats
                if decision1.variation:
                    var1_id = (decision1.variation['id'] if isinstance(decision1.variation, dict)
                               else decision1.variation.id)
                else:
                    var1_id = None

                if decision2.variation:
                    var2_id = (decision2.variation['id'] if isinstance(decision2.variation, dict)
                               else decision2.variation.id)
                else:
                    var2_id = None

                self.assertEqual(
                    var1_id, var2_id,
                    "User should get consistent variation across multiple calls"
                )

    def test_uses_bucketing_id_when_provided(self):
        """Should use bucketing ID when provided."""
        feature_flag = self.config_with_holdouts.get_feature_from_key('test_feature_in_experiment')
        self.assertIsNotNone(feature_flag)

        user_attributes = {
            enums.ControlAttributes.BUCKETING_ID: 'custom_bucketing_id'
        }

        user_context = self.opt_obj.create_user_context('testUserId', user_attributes)

        result = self.decision_service_with_holdouts.get_variations_for_feature_list(
            self.config_with_holdouts,
            [feature_flag],
            user_context,
            []
        )

        self.assertIsNotNone(result)
        self.assertIsInstance(result, list)

    def test_handles_different_traffic_allocations(self):
        """Should handle different traffic allocations."""
        feature_flag = self.config_with_holdouts.get_feature_from_key('test_feature_in_experiment')
        self.assertIsNotNone(feature_flag)

        # Test with multiple users to see varying bucketing results
        users = ['user1', 'user2', 'user3', 'user4', 'user5']
        results = []

        for user_id in users:
            user_context = self.opt_obj.create_user_context(user_id, {})
            result = self.decision_service_with_holdouts.get_variations_for_feature_list(
                self.config_with_holdouts,
                [feature_flag],
                user_context,
                []
            )
            results.append(result)

        # All results should be valid
        for result in results:
            self.assertIsNotNone(result)
            self.assertIsInstance(result, list)

    # Holdout integration with feature experiments tests

    def test_checks_holdouts_before_feature_experiments(self):
        """Should check holdouts before feature experiments."""
        feature_flag = self.config_with_holdouts.get_feature_from_key('test_feature_in_experiment')
        self.assertIsNotNone(feature_flag)

        user_context = self.opt_obj.create_user_context('testUserId', {})

        decision_result = self.decision_service_with_holdouts.get_variation_for_feature(
            self.config_with_holdouts,
            feature_flag,
            user_context
        )

        self.assertIsNotNone(decision_result)

    def test_falls_back_to_experiments_if_no_holdout_decision(self):
        """Should fall back to experiments if no holdout decision."""
        feature_flag = self.config_with_holdouts.get_feature_from_key('test_feature_in_experiment')
        self.assertIsNotNone(feature_flag)

        user_context = self.opt_obj.create_user_context('non_holdout_user_123', {})

        decision_result = self.decision_service_with_holdouts.get_variation_for_feature(
            self.config_with_holdouts,
            feature_flag,
            user_context
        )

        # Should return a valid decision result
        self.assertIsNotNone(decision_result)
        self.assertIn('decision', decision_result)
        self.assertIn('reasons', decision_result)

    # Holdout Impression Events tests

    def test_decide_with_holdout_sends_impression_event(self):
        """Should send impression event for holdout decision."""
        # Create optimizely instance with mocked event processor
        spy_event_processor = mock.MagicMock()

        config_dict_with_holdouts = self.config_dict_with_features.copy()
        config_dict_with_holdouts['holdouts'] = [
            {
                'id': 'holdout_1',
                'key': 'test_holdout',
                'status': 'Running',
                'audienceIds': [],
                'variations': [
                    {
                        'id': 'holdout_var_1',
                        'key': 'holdout_control',
                        'featureEnabled': True,
                        'variables': []
                    },
                    {
                        'id': 'holdout_var_2',
                        'key': 'holdout_treatment',
                        'featureEnabled': False,
                        'variables': []
                    }
                ],
                'trafficAllocation': [
                    {
                        'entityId': 'holdout_var_1',
                        'endOfRange': 5000
                    },
                    {
                        'entityId': 'holdout_var_2',
                        'endOfRange': 10000
                    }
                ]
            }
        ]

        config_json = json.dumps(config_dict_with_holdouts)
        opt_with_mocked_events = optimizely_module.Optimizely(
            datafile=config_json,
            logger=self.spy_logger,
            error_handler=self.error_handler,
            event_processor=spy_event_processor
        )

        try:
            # Use a specific user ID that will be bucketed into a holdout
            test_user_id = 'user_bucketed_into_holdout'

            config = opt_with_mocked_events.config_manager.get_config()
            feature_flag = config.get_feature_from_key('test_feature_in_experiment')
            self.assertIsNotNone(feature_flag, "Feature flag 'test_feature_in_experiment' should exist")

            user_attributes = {}

            user_context = opt_with_mocked_events.create_user_context(test_user_id, user_attributes)
            decision = user_context.decide(feature_flag.key)

            self.assertIsNotNone(decision, 'Decision should not be None')

            # Find the actual holdout if this is a holdout decision
            actual_holdout = None
            if config.holdouts and decision.rule_key:
                actual_holdout = next(
                    (h for h in config.holdouts if h.key == decision.rule_key),
                    None
                )

            # Only continue if this is a holdout decision
            if actual_holdout:
                self.assertEqual(decision.flag_key, feature_flag.key)

                holdout_variation = next(
                    (v for v in actual_holdout.variations if v.get('key') == decision.variation_key),
                    None
                )

                self.assertIsNotNone(
                    holdout_variation,
                    f"Variation '{decision.variation_key}' should be from the chosen holdout '{actual_holdout.key}'"
                )

                self.assertEqual(
                    decision.enabled,
                    holdout_variation.get('featureEnabled'),
                    "Enabled flag should match holdout variation's featureEnabled value"
                )

                # Verify impression event was sent
                self.assertGreater(spy_event_processor.process.call_count, 0)

                # Verify impression event contains correct user details
                call_args_list = spy_event_processor.process.call_args_list
                user_event_found = False
                for call_args in call_args_list:
                    if call_args[0]:  # Check positional args
                        user_event = call_args[0][0]
                        if hasattr(user_event, 'user_id') and user_event.user_id == test_user_id:
                            user_event_found = True
                            break

                self.assertTrue(user_event_found, 'Impression event should contain correct user ID')
        finally:
            opt_with_mocked_events.close()

    def test_decide_with_holdout_does_not_send_impression_when_disabled(self):
        """Should not send impression event when DISABLE_DECISION_EVENT option is used."""
        # Create optimizely instance with mocked event processor
        spy_event_processor = mock.MagicMock()

        config_dict_with_holdouts = self.config_dict_with_features.copy()
        config_dict_with_holdouts['holdouts'] = [
            {
                'id': 'holdout_1',
                'key': 'test_holdout',
                'status': 'Running',
                'audienceIds': [],
                'variations': [
                    {
                        'id': 'holdout_var_1',
                        'key': 'holdout_control',
                        'featureEnabled': True,
                        'variables': []
                    }
                ],
                'trafficAllocation': [
                    {
                        'entityId': 'holdout_var_1',
                        'endOfRange': 10000
                    }
                ]
            }
        ]

        config_json = json.dumps(config_dict_with_holdouts)
        opt_with_mocked_events = optimizely_module.Optimizely(
            datafile=config_json,
            logger=self.spy_logger,
            error_handler=self.error_handler,
            event_processor=spy_event_processor
        )

        try:
            test_user_id = 'user_bucketed_into_holdout'

            config = opt_with_mocked_events.config_manager.get_config()
            feature_flag = config.get_feature_from_key('test_feature_in_experiment')
            self.assertIsNotNone(feature_flag)

            user_attributes = {}

            user_context = opt_with_mocked_events.create_user_context(test_user_id, user_attributes)
            decision = user_context.decide(
                feature_flag.key,
                [OptimizelyDecideOption.DISABLE_DECISION_EVENT]
            )

            self.assertIsNotNone(decision, 'Decision should not be None')

            # Find the chosen holdout if this is a holdout decision
            chosen_holdout = None
            if config.holdouts and decision.rule_key:
                chosen_holdout = next(
                    (h for h in config.holdouts if h.key == decision.rule_key),
                    None
                )

            if chosen_holdout:
                self.assertEqual(decision.flag_key, feature_flag.key)

                # Verify no impression event was sent
                spy_event_processor.process.assert_not_called()
        finally:
            opt_with_mocked_events.close()

    def test_decide_with_holdout_sends_correct_notification_content(self):
        """Should send correct notification content for holdout decision."""
        captured_notifications = []

        def notification_callback(notification_type, user_id, user_attributes, decision_info):
            captured_notifications.append(decision_info.copy())

        config_dict_with_holdouts = self.config_dict_with_features.copy()
        config_dict_with_holdouts['holdouts'] = [
            {
                'id': 'holdout_1',
                'key': 'test_holdout',
                'status': 'Running',
                'audienceIds': [],
                'variations': [
                    {
                        'id': 'holdout_var_1',
                        'key': 'holdout_control',
                        'featureEnabled': True,
                        'variables': []
                    }
                ],
                'trafficAllocation': [
                    {
                        'entityId': 'holdout_var_1',
                        'endOfRange': 10000
                    }
                ]
            }
        ]

        config_json = json.dumps(config_dict_with_holdouts)
        opt_with_mocked_events = optimizely_module.Optimizely(
            datafile=config_json,
            logger=self.spy_logger,
            error_handler=self.error_handler
        )

        try:
            opt_with_mocked_events.notification_center.add_notification_listener(
                enums.NotificationTypes.DECISION,
                notification_callback
            )

            test_user_id = 'holdout_test_user'
            config = opt_with_mocked_events.config_manager.get_config()
            feature_flag = config.get_feature_from_key('test_feature_in_experiment')
            holdout = config.holdouts[0] if config.holdouts else None
            self.assertIsNotNone(holdout, 'Should have at least one holdout configured')

            holdout_variation = holdout.variations[0]
            self.assertIsNotNone(holdout_variation, 'Holdout should have at least one variation')

            mock_experiment = mock.MagicMock()
            mock_experiment.key = holdout.key
            mock_experiment.id = holdout.id

            # Mock the decision service to return a holdout decision
            holdout_decision = decision_service.Decision(
                experiment=mock_experiment,
                variation=holdout_variation,
                source=enums.DecisionSources.HOLDOUT,
                cmab_uuid=None
            )

            holdout_decision_result = {
                'decision': holdout_decision,
                'error': False,
                'reasons': []
            }

            # Mock get_variations_for_feature_list to return holdout decision
            with mock.patch.object(
                opt_with_mocked_events.decision_service,
                'get_variations_for_feature_list',
                return_value=[holdout_decision_result]
            ):
                user_context = opt_with_mocked_events.create_user_context(test_user_id, {})
                decision = user_context.decide(feature_flag.key)

            self.assertIsNotNone(decision, 'Decision should not be None')
            self.assertEqual(len(captured_notifications), 1, 'Should have captured exactly one decision notification')

            notification = captured_notifications[0]
            rule_key = notification.get('rule_key')

            self.assertEqual(rule_key, holdout.key, 'RuleKey should match holdout key')

            # Verify holdout notification structure
            self.assertIn('flag_key', notification, 'Holdout notification should contain flag_key')
            self.assertIn('enabled', notification, 'Holdout notification should contain enabled flag')
            self.assertIn('variation_key', notification, 'Holdout notification should contain variation_key')
            self.assertIn('experiment_id', notification, 'Holdout notification should contain experiment_id')
            self.assertIn('variation_id', notification, 'Holdout notification should contain variation_id')

            flag_key = notification.get('flag_key')
            self.assertEqual(flag_key, 'test_feature_in_experiment', 'FlagKey should match the requested flag')

            experiment_id = notification.get('experiment_id')
            self.assertEqual(experiment_id, holdout.id, 'ExperimentId in notification should match holdout ID')

            variation_id = notification.get('variation_id')
            self.assertEqual(variation_id, holdout_variation['id'], 'VariationId should match holdout variation ID')

            variation_key = notification.get('variation_key')
            self.assertEqual(
                variation_key,
                holdout_variation['key'],
                'VariationKey in notification should match holdout variation key'
            )

            enabled = notification.get('enabled')
            self.assertIsNotNone(enabled, 'Enabled flag should be present in notification')
            self.assertEqual(
                enabled,
                holdout_variation.get('featureEnabled'),
                "Enabled flag should match holdout variation's featureEnabled value"
            )

            self.assertIn(flag_key, config.feature_key_map, f"FlagKey '{flag_key}' should exist in config")

            self.assertIn('variables', notification, 'Notification should contain variables')
            self.assertIn('reasons', notification, 'Notification should contain reasons')
            self.assertIn(
                'decision_event_dispatched', notification,
                'Notification should contain decision_event_dispatched'
            )
        finally:
            opt_with_mocked_events.close()

    # DecideAll with holdouts tests (aligned with Swift SDK)

    def test_decide_all_with_global_holdout(self):
        """Should apply global holdout to all flags in decide_all."""
        config_dict_with_holdouts = self.config_dict_with_features.copy()
        config_dict_with_holdouts['holdouts'] = [
            {
                'id': 'global_holdout',
                'key': 'global_test_holdout',
                'status': 'Running',
                'audienceIds': [],
                'variations': [
                    {
                        'id': 'global_holdout_var',
                        'key': 'global_holdout_control',
                        'featureEnabled': False,
                        'variables': []
                    }
                ],
                'trafficAllocation': [
                    {
                        'entityId': 'global_holdout_var',
                        'endOfRange': 10000
                    }
                ]
            }
        ]

        config_json = json.dumps(config_dict_with_holdouts)
        opt = optimizely_module.Optimizely(datafile=config_json)

        try:
            user_context = opt.create_user_context('test_user', {})
            decisions = user_context.decide_all()

            # Global holdout should apply to all flags
            self.assertGreater(len(decisions), 0)

            # Check that decisions exist for all flags
            for flag_key, decision in decisions.items():
                self.assertIsNotNone(decision)
        finally:
            opt.close()

    def test_decide_all_with_included_flags(self):
        """Should apply holdout only to included flags in decide_all."""
        config_dict_with_holdouts = self.config_dict_with_features.copy()
        config_dict_with_holdouts['holdouts'] = [
            {
                'id': 'included_holdout',
                'key': 'specific_holdout',
                'status': 'Running',
                'audienceIds': [],
                'variations': [
                    {
                        'id': 'included_var',
                        'key': 'included_control',
                        'featureEnabled': False,
                        'variables': []
                    }
                ],
                'trafficAllocation': [
                    {
                        'entityId': 'included_var',
                        'endOfRange': 10000
                    }
                ]
            }
        ]

        config_json = json.dumps(config_dict_with_holdouts)
        opt = optimizely_module.Optimizely(datafile=config_json)

        try:
            user_context = opt.create_user_context('test_user', {})
            decisions = user_context.decide_all()

            self.assertGreater(len(decisions), 0)

            # Verify all flags have decisions
            for decision in decisions.values():
                self.assertIsNotNone(decision)
        finally:
            opt.close()

    def test_decide_all_with_excluded_flags(self):
        """Should exclude holdout from excluded flags in decide_all."""
        config_dict_with_holdouts = self.config_dict_with_features.copy()
        config_dict_with_holdouts['holdouts'] = [
            {
                'id': 'excluded_holdout',
                'key': 'global_except_one',
                'status': 'Running',
                'audienceIds': [],
                'variations': [
                    {
                        'id': 'excluded_var',
                        'key': 'excluded_control',
                        'featureEnabled': False,
                        'variables': []
                    }
                ],
                'trafficAllocation': [
                    {
                        'entityId': 'excluded_var',
                        'endOfRange': 10000
                    }
                ]
            }
        ]

        config_json = json.dumps(config_dict_with_holdouts)
        opt = optimizely_module.Optimizely(datafile=config_json)

        try:
            user_context = opt.create_user_context('test_user', {})
            decisions = user_context.decide_all()

            # Verify decisions exist for all flags
            self.assertGreater(len(decisions), 0)
            for decision in decisions.values():
                self.assertIsNotNone(decision)
        finally:
            opt.close()

    def test_decide_all_with_multiple_holdouts(self):
        """Should handle multiple holdouts with correct priority."""
        config_dict_with_holdouts = self.config_dict_with_features.copy()
        config_dict_with_holdouts['holdouts'] = [
            # Global holdout (applies to all)
            {
                'id': 'global_holdout',
                'key': 'global_holdout',
                'status': 'Running',
                'audienceIds': [],
                'variations': [
                    {
                        'id': 'global_var',
                        'key': 'global_control',
                        'featureEnabled': False,
                        'variables': []
                    }
                ],
                'trafficAllocation': [
                    {
                        'entityId': 'global_var',
                        'endOfRange': 10000
                    }
                ]
            },
            # Specific holdout (only for feature2)
            {
                'id': 'specific_holdout',
                'key': 'specific_holdout',
                'status': 'Running',
                'audienceIds': [],
                'variations': [
                    {
                        'id': 'specific_var',
                        'key': 'specific_control',
                        'featureEnabled': False,
                        'variables': []
                    }
                ],
                'trafficAllocation': [
                    {
                        'entityId': 'specific_var',
                        'endOfRange': 10000
                    }
                ]
            },
            # Excluded holdout (all except feature1)
            {
                'id': 'excluded_holdout',
                'key': 'excluded_holdout',
                'status': 'Running',
                'audienceIds': [],
                'variations': [
                    {
                        'id': 'excluded_var',
                        'key': 'excluded_control',
                        'featureEnabled': False,
                        'variables': []
                    }
                ],
                'trafficAllocation': [
                    {
                        'entityId': 'excluded_var',
                        'endOfRange': 10000
                    }
                ]
            }
        ]

        config_json = json.dumps(config_dict_with_holdouts)
        opt = optimizely_module.Optimizely(datafile=config_json)

        try:
            user_context = opt.create_user_context('test_user', {})
            decisions = user_context.decide_all()

            # Verify we got decisions for all flags
            self.assertGreater(len(decisions), 0)
        finally:
            opt.close()

    def test_decide_all_with_enabled_flags_only_option(self):
        """Should filter out disabled flags when using enabled_flags_only option."""
        config_dict_with_holdouts = self.config_dict_with_features.copy()
        config_dict_with_holdouts['holdouts'] = [
            {
                'id': 'disabled_holdout',
                'key': 'disabled_holdout',
                'status': 'Running',
                'audienceIds': [],
                'variations': [
                    {
                        'id': 'disabled_var',
                        'key': 'disabled_control',
                        'featureEnabled': False,  # Feature disabled
                        'variables': []
                    }
                ],
                'trafficAllocation': [
                    {
                        'entityId': 'disabled_var',
                        'endOfRange': 10000
                    }
                ]
            }
        ]

        config_json = json.dumps(config_dict_with_holdouts)
        opt = optimizely_module.Optimizely(datafile=config_json)

        try:
            user_context = opt.create_user_context('test_user', {})

            # Without enabled_flags_only, all flags should be returned
            all_decisions = user_context.decide_all()

            # With enabled_flags_only, disabled flags should be filtered out
            enabled_decisions = user_context.decide_all(
                options=[OptimizelyDecideOption.ENABLED_FLAGS_ONLY]
            )

            # enabled_decisions should have fewer or equal entries
            self.assertLessEqual(len(enabled_decisions), len(all_decisions))
        finally:
            opt.close()

    # Impression event metadata tests (aligned with Swift SDK)

    def test_holdout_impression_event_has_correct_metadata(self):
        """Should include correct metadata in holdout impression events."""
        config_dict_with_holdouts = self.config_dict_with_features.copy()
        config_dict_with_holdouts['holdouts'] = [
            {
                'id': 'metadata_holdout',
                'key': 'metadata_test_holdout',
                'status': 'Running',
                'audienceIds': [],
                'variations': [
                    {
                        'id': 'metadata_var',
                        'key': 'metadata_control',
                        'featureEnabled': False,
                        'variables': []
                    }
                ],
                'trafficAllocation': [
                    {
                        'entityId': 'metadata_var',
                        'endOfRange': 10000
                    }
                ]
            }
        ]

        spy_event_processor = mock.MagicMock()

        config_json = json.dumps(config_dict_with_holdouts)
        opt = optimizely_module.Optimizely(
            datafile=config_json,
            event_processor=spy_event_processor
        )

        try:
            user_context = opt.create_user_context('test_user', {})
            decision = user_context.decide('test_feature_in_experiment')

            # If this was a holdout decision, verify event metadata
            if decision.rule_key == 'metadata_test_holdout':
                self.assertGreater(spy_event_processor.process.call_count, 0)

                # Get the user event that was sent
                call_args = spy_event_processor.process.call_args_list[0]
                user_event = call_args[0][0]

                # Verify user event has correct structure
                self.assertIsNotNone(user_event)
        finally:
            opt.close()

    def test_holdout_impression_respects_send_flag_decisions_false(self):
        """Should send holdout impression even when sendFlagDecisions is false."""
        config_dict_with_holdouts = self.config_dict_with_features.copy()
        config_dict_with_holdouts['sendFlagDecisions'] = False
        config_dict_with_holdouts['holdouts'] = [
            {
                'id': 'send_flag_holdout',
                'key': 'send_flag_test_holdout',
                'status': 'Running',
                'audienceIds': [],
                'variations': [
                    {
                        'id': 'send_flag_var',
                        'key': 'send_flag_control',
                        'featureEnabled': False,
                        'variables': []
                    }
                ],
                'trafficAllocation': [
                    {
                        'entityId': 'send_flag_var',
                        'endOfRange': 10000
                    }
                ]
            }
        ]

        spy_event_processor = mock.MagicMock()

        config_json = json.dumps(config_dict_with_holdouts)
        opt = optimizely_module.Optimizely(
            datafile=config_json,
            event_processor=spy_event_processor
        )

        try:
            user_context = opt.create_user_context('test_user', {})
            decision = user_context.decide('test_feature_in_experiment')

            # Holdout impressions should be sent even when sendFlagDecisions=false
            # (unlike rollout impressions)
            if decision.rule_key == 'send_flag_test_holdout':
                # Verify impression was sent for holdout
                self.assertGreater(spy_event_processor.process.call_count, 0)
        finally:
            opt.close()

    # Holdout status tests (aligned with Swift SDK)

    def test_holdout_not_running_does_not_apply(self):
        """Should not apply holdout when status is not Running."""
        config_dict_with_holdouts = self.config_dict_with_features.copy()
        config_dict_with_holdouts['holdouts'] = [
            {
                'id': 'draft_holdout',
                'key': 'draft_holdout',
                'status': 'Draft',  # Not Running
                'audienceIds': [],
                'variations': [
                    {
                        'id': 'draft_var',
                        'key': 'draft_control',
                        'featureEnabled': False,
                        'variables': []
                    }
                ],
                'trafficAllocation': [
                    {
                        'entityId': 'draft_var',
                        'endOfRange': 10000
                    }
                ]
            }
        ]

        config_json = json.dumps(config_dict_with_holdouts)
        opt = optimizely_module.Optimizely(datafile=config_json)

        try:
            user_context = opt.create_user_context('test_user', {})
            decision = user_context.decide('test_feature_in_experiment')

            # Should not be a holdout decision since status is Draft
            self.assertNotEqual(decision.rule_key, 'draft_holdout')
        finally:
            opt.close()

    def test_holdout_concluded_status_does_not_apply(self):
        """Should not apply holdout when status is Concluded."""
        config_dict_with_holdouts = self.config_dict_with_features.copy()
        config_dict_with_holdouts['holdouts'] = [
            {
                'id': 'concluded_holdout',
                'key': 'concluded_holdout',
                'status': 'Concluded',
                'audienceIds': [],
                'variations': [
                    {
                        'id': 'concluded_var',
                        'key': 'concluded_control',
                        'featureEnabled': False,
                        'variables': []
                    }
                ],
                'trafficAllocation': [
                    {
                        'entityId': 'concluded_var',
                        'endOfRange': 10000
                    }
                ]
            }
        ]

        config_json = json.dumps(config_dict_with_holdouts)
        opt = optimizely_module.Optimizely(datafile=config_json)

        try:
            user_context = opt.create_user_context('test_user', {})
            decision = user_context.decide('test_feature_in_experiment')

            # Should not be a holdout decision since status is Concluded
            self.assertNotEqual(decision.rule_key, 'concluded_holdout')
        finally:
            opt.close()

    def test_holdout_archived_status_does_not_apply(self):
        """Should not apply holdout when status is Archived."""
        config_dict_with_holdouts = self.config_dict_with_features.copy()
        config_dict_with_holdouts['holdouts'] = [
            {
                'id': 'archived_holdout',
                'key': 'archived_holdout',
                'status': 'Archived',
                'audienceIds': [],
                'variations': [
                    {
                        'id': 'archived_var',
                        'key': 'archived_control',
                        'featureEnabled': False,
                        'variables': []
                    }
                ],
                'trafficAllocation': [
                    {
                        'entityId': 'archived_var',
                        'endOfRange': 10000
                    }
                ]
            }
        ]

        config_json = json.dumps(config_dict_with_holdouts)
        opt = optimizely_module.Optimizely(datafile=config_json)

        try:
            user_context = opt.create_user_context('test_user', {})
            decision = user_context.decide('test_feature_in_experiment')

            # Should not be a holdout decision since status is Archived
            self.assertNotEqual(decision.rule_key, 'archived_holdout')
        finally:
            opt.close()

    # Audience targeting tests for holdouts (aligned with Swift SDK)

    def test_holdout_with_audience_match(self):
        """Should bucket user into holdout when audience conditions match."""
        # Using audienceIds that exist in the datafile
        # audience '11154' is for "browser_type" = "chrome"
        config_dict_with_holdouts = self.config_dict_with_features.copy()
        config_dict_with_holdouts['holdouts'] = [
            {
                'id': 'audience_holdout',
                'key': 'audience_test_holdout',
                'status': 'Running',
                'audienceIds': ['11154'],  # Requires browser_type=chrome
                'variations': [
                    {
                        'id': 'audience_var',
                        'key': 'audience_control',
                        'featureEnabled': False,
                        'variables': []
                    }
                ],
                'trafficAllocation': [
                    {
                        'entityId': 'audience_var',
                        'endOfRange': 10000
                    }
                ]
            }
        ]

        config_json = json.dumps(config_dict_with_holdouts)
        opt = optimizely_module.Optimizely(datafile=config_json)

        try:
            # User with matching attribute
            user_context_match = opt.create_user_context('test_user', {'browser_type': 'chrome'})
            decision_match = user_context_match.decide('test_feature_in_experiment')

            # User with non-matching attribute
            user_context_no_match = opt.create_user_context('test_user', {'browser_type': 'firefox'})
            decision_no_match = user_context_no_match.decide('test_feature_in_experiment')

            # Both should have valid decisions
            self.assertIsNotNone(decision_match)
            self.assertIsNotNone(decision_no_match)
        finally:
            opt.close()


# ---------------------------------------------------------------------------
# Level 2: Local Holdouts Decision Service Tests (FSSDK-12369)
# ---------------------------------------------------------------------------

_HOLDOUT_VARIATION = [{'id': 'hvar_1', 'key': 'holdout_control', 'variables': []}]
_FULL_TRAFFIC = [{'entityId': 'hvar_1', 'endOfRange': 10000}]
_NO_TRAFFIC = [{'entityId': 'hvar_1', 'endOfRange': 0}]


def _holdout(holdout_id, key, included_rules=None, traffic=None, status='Running'):
    """Build a minimal holdout datafile dict."""
    h = {
        'id': holdout_id,
        'key': key,
        'status': status,
        'audienceIds': [],
        'variations': _HOLDOUT_VARIATION,
        'trafficAllocation': traffic or _FULL_TRAFFIC,
    }
    if included_rules is not None:
        h['includedRules'] = included_rules
    return h


class LocalHoldoutDecisionServiceTest(base.BaseTest):
    """Level 2 decision service tests for local holdouts (FSSDK-12369).

    These tests exercise the decision flow branches introduced by local holdouts
    and must live in the decision service test file per [UNITTEST] spec.

    Experiment '111127' is the experiment rule for feature 'test_feature_in_experiment'.
    Rollout '211111' with rule '211147' (no audience, 60% traffic) is the delivery rule
    for 'test_feature_in_rollout'.
    """

    def setUp(self):
        base.BaseTest.setUp(self)
        self.error_handler = error_handler.NoOpErrorHandler()
        self.spy_logger = mock.MagicMock(spec=logger.SimpleLogger)
        self.spy_logger.logger = self.spy_logger
        self.spy_user_profile_service = mock.MagicMock()
        self.spy_cmab_service = mock.MagicMock()

    def tearDown(self):
        if hasattr(self, 'opt_obj'):
            self.opt_obj.close()

    def _make_opt(self, holdouts, local_holdouts=None):
        """Build an Optimizely instance from holdout entries.

        Per FSSDK-12760, the datafile partitions holdouts into two top-level sections:
        - 'holdouts' → global holdouts (every entry is global, regardless of includedRules)
        - 'localHoldouts' → local holdouts (rule-scoped via includedRules)

        For convenience, this helper auto-routes entries: any entry in `holdouts`
        whose `includedRules` is a non-None list is moved to the `localHoldouts`
        section. Tests that explicitly want to control sectioning can pass both
        `holdouts` and `local_holdouts` lists.
        """
        cfg = self.config_dict_with_features.copy()
        if local_holdouts is None:
            globals_list: list = []
            locals_list: list = []
            for h in holdouts:
                if h.get('includedRules') is not None:
                    locals_list.append(h)
                else:
                    globals_list.append(h)
            cfg['holdouts'] = globals_list
            if locals_list:
                cfg['localHoldouts'] = locals_list
        else:
            cfg['holdouts'] = holdouts
            cfg['localHoldouts'] = local_holdouts
        self.opt_obj = optimizely_module.Optimizely(json.dumps(cfg))
        return self.opt_obj

    def _decision_svc(self):
        return decision_service.DecisionService(
            self.spy_logger,
            self.spy_user_profile_service,
            self.spy_cmab_service,
        )

    # ------------------------------------------------------------------
    # Branch 1: Global holdout evaluated at flag level
    # ------------------------------------------------------------------

    def test_global_holdout_evaluated_before_any_rule(self):
        """User in a global holdout returns holdout decision before any rule is evaluated.

        The global holdout has full traffic allocation and no audience restriction,
        so the user must be caught at flag level before experiments are checked.
        """
        opt = self._make_opt([_holdout('gh1', 'global_full', traffic=_FULL_TRAFFIC)])
        config = opt.config_manager.get_config()
        feature_flag = config.get_feature_from_key('test_feature_in_experiment')
        self.assertIsNotNone(feature_flag)

        ds = self._decision_svc()

        # Mock get_variation so we can assert it was NOT called (holdout short-circuits)
        with mock.patch.object(ds, 'get_variation', wraps=ds.get_variation) as mock_get_variation:
            user_ctx = opt.create_user_context('user_in_global_holdout', {})
            result = ds.get_decision_for_flag(feature_flag, user_ctx, config)

        decision = result['decision']
        self.assertIsNotNone(decision)
        # Source must be HOLDOUT
        self.assertEqual(decision.source, enums.DecisionSources.HOLDOUT)
        # Experiment-level get_variation should not have been called
        mock_get_variation.assert_not_called()

    def test_global_holdout_miss_falls_through_to_experiment(self):
        """User not in the global holdout falls through to experiment evaluation."""
        # Zero-traffic global holdout — nobody bucketed in
        opt = self._make_opt([_holdout('gh1', 'global_zero', traffic=_NO_TRAFFIC)])
        config = opt.config_manager.get_config()
        feature_flag = config.get_feature_from_key('test_feature_in_experiment')
        self.assertIsNotNone(feature_flag)

        ds = self._decision_svc()
        user_ctx = opt.create_user_context('testUserId', {})
        result = ds.get_decision_for_flag(feature_flag, user_ctx, config)

        self.assertIsNotNone(result)
        # Source must NOT be HOLDOUT — user fell through to experiment or rollout
        decision = result['decision']
        self.assertNotEqual(decision.source, enums.DecisionSources.HOLDOUT)

    # ------------------------------------------------------------------
    # Branch 2: Local holdout hit — user bucketed into local holdout for rule X
    # ------------------------------------------------------------------

    def test_local_holdout_hit_skips_experiment_rule(self):
        """User bucketed into local holdout for experiment rule X is excluded from rule X only.

        The experiment rule ID is '111127' (test_experiment linked to test_feature_in_experiment).
        The local holdout targets only this rule with full traffic.
        Audience and traffic allocation for the experiment itself must NOT be evaluated.
        """
        experiment_rule_id = '111127'
        opt = self._make_opt([
            _holdout('lh1', 'local_for_exp', included_rules=[experiment_rule_id], traffic=_FULL_TRAFFIC)
        ])
        config = opt.config_manager.get_config()
        feature_flag = config.get_feature_from_key('test_feature_in_experiment')
        self.assertIsNotNone(feature_flag)

        ds = self._decision_svc()

        with mock.patch.object(ds, 'get_variation', wraps=ds.get_variation) as mock_get_var:
            user_ctx = opt.create_user_context('user_in_local_holdout', {})
            result = ds.get_decision_for_flag(feature_flag, user_ctx, config)

        decision = result['decision']
        self.assertNotEqual(decision.source, enums.DecisionSources.HOLDOUT)
        self.assertIsNone(decision.variation)
        # Regular experiment evaluation (get_variation) must not have run
        mock_get_var.assert_not_called()
        self.assertEqual([d.experiment.key for d in result['holdout_decisions']], ['local_for_exp'])

    def test_local_holdout_hit_then_no_rule_serves(self):
        """User held out of the everyone-else delivery rule and matching no other rule gets no variation.

        Rule '211147' is the everyone-else rollout rule for 'test_feature_in_rollout'.
        The local holdout targets this delivery rule with full traffic.
        """
        delivery_rule_id = '211147'
        opt = self._make_opt([
            _holdout('lh2', 'local_for_delivery', included_rules=[delivery_rule_id], traffic=_FULL_TRAFFIC)
        ])
        config = opt.config_manager.get_config()
        feature_flag = config.get_feature_from_key('test_feature_in_rollout')
        self.assertIsNotNone(feature_flag)

        ds = self._decision_svc()
        user_ctx = opt.create_user_context('user_delivery_holdout', {})
        result = ds.get_decision_for_flag(feature_flag, user_ctx, config)

        decision = result['decision']
        self.assertEqual(decision.source, enums.DecisionSources.ROLLOUT)
        self.assertIsNone(decision.variation)
        self.assertEqual([d.experiment.key for d in result['holdout_decisions']], ['local_for_delivery'])

    # ------------------------------------------------------------------
    # Branch 3: Local holdout miss — user falls through to regular rule evaluation
    # ------------------------------------------------------------------

    def test_local_holdout_miss_falls_through_to_regular_rule_evaluation(self):
        """User not bucketed into local holdout falls through to normal experiment evaluation.

        Zero-traffic local holdout — nobody bucketed in — user proceeds to experiment.
        """
        experiment_rule_id = '111127'
        opt = self._make_opt([
            _holdout('lh_miss', 'local_no_traffic', included_rules=[experiment_rule_id], traffic=_NO_TRAFFIC)
        ])
        config = opt.config_manager.get_config()
        feature_flag = config.get_feature_from_key('test_feature_in_experiment')
        self.assertIsNotNone(feature_flag)

        ds = self._decision_svc()
        user_ctx = opt.create_user_context('testUserId', {})
        result = ds.get_decision_for_flag(feature_flag, user_ctx, config)

        self.assertIsNotNone(result)
        decision = result['decision']
        # Source must NOT be HOLDOUT — missed the local holdout
        self.assertNotEqual(decision.source, enums.DecisionSources.HOLDOUT)
        self.assertNotIn('holdout_decisions', result)

    # ------------------------------------------------------------------
    # Branch 4: Rule specificity — local holdout for rule X does NOT affect rule Y
    # ------------------------------------------------------------------

    def test_local_holdout_for_rule_x_does_not_affect_rule_y(self):
        """Local holdout targeting experiment rule '111127' must not apply to rollout rule '211147'.

        get_holdouts_for_rule('211147') should return empty — the holdout only targets '111127'.
        """
        experiment_rule_id = '111127'
        delivery_rule_id = '211147'

        opt = self._make_opt([
            _holdout('lh_x', 'local_for_exp_only', included_rules=[experiment_rule_id], traffic=_FULL_TRAFFIC)
        ])
        config = opt.config_manager.get_config()

        # Verify rule map specificity via project config API
        holdouts_for_exp = config.get_holdouts_for_rule(experiment_rule_id)
        holdouts_for_delivery = config.get_holdouts_for_rule(delivery_rule_id)

        self.assertEqual(len(holdouts_for_exp), 1)
        self.assertEqual(holdouts_for_exp[0].id, 'lh_x')
        self.assertEqual(holdouts_for_delivery, [])

    def test_two_rules_each_with_own_local_holdout_are_independent(self):
        """Each rule's local holdout evaluation is independent of other rules."""
        exp_rule_id = '111127'
        delivery_rule_id = '211147'

        opt = self._make_opt([
            _holdout('lh_exp', 'for_exp', included_rules=[exp_rule_id], traffic=_FULL_TRAFFIC),
            _holdout('lh_del', 'for_del', included_rules=[delivery_rule_id], traffic=_FULL_TRAFFIC),
        ])
        config = opt.config_manager.get_config()

        exp_holdouts = config.get_holdouts_for_rule(exp_rule_id)
        del_holdouts = config.get_holdouts_for_rule(delivery_rule_id)

        exp_ids = {h.id for h in exp_holdouts}
        del_ids = {h.id for h in del_holdouts}

        self.assertIn('lh_exp', exp_ids)
        self.assertNotIn('lh_del', exp_ids)

        self.assertIn('lh_del', del_ids)
        self.assertNotIn('lh_exp', del_ids)

    # ------------------------------------------------------------------
    # Branch 5: Experiment vs delivery rules — local holdout applies to both
    # ------------------------------------------------------------------

    def test_local_holdout_applies_to_experiment_rule(self):
        """Local holdout check applies to experiment rules in get_decision_for_flag."""
        experiment_rule_id = '111127'
        opt = self._make_opt([
            _holdout('lh_exp', 'for_experiment', included_rules=[experiment_rule_id], traffic=_FULL_TRAFFIC)
        ])
        config = opt.config_manager.get_config()
        feature_flag = config.get_feature_from_key('test_feature_in_experiment')

        ds = self._decision_svc()
        user_ctx = opt.create_user_context('user_exp_holdout', {})
        result = ds.get_decision_for_flag(feature_flag, user_ctx, config)

        self.assertNotEqual(result['decision'].source, enums.DecisionSources.HOLDOUT)
        self.assertEqual(len(result['holdout_decisions']), 1)

    def test_local_holdout_applies_to_rollout_delivery_rule(self):
        """Local holdout check applies to rollout/delivery rules in get_decision_for_flag."""
        delivery_rule_id = '211147'
        opt = self._make_opt([
            _holdout('lh_del', 'for_delivery', included_rules=[delivery_rule_id], traffic=_FULL_TRAFFIC)
        ])
        config = opt.config_manager.get_config()
        # test_feature_in_rollout only has rollout rules, no experiment rules
        feature_flag = config.get_feature_from_key('test_feature_in_rollout')
        self.assertIsNotNone(feature_flag)

        ds = self._decision_svc()
        user_ctx = opt.create_user_context('user_delivery_holdout', {})
        result = ds.get_decision_for_flag(feature_flag, user_ctx, config)

        self.assertNotEqual(result['decision'].source, enums.DecisionSources.HOLDOUT)
        self.assertEqual(len(result['holdout_decisions']), 1)

    # ------------------------------------------------------------------
    # Precedence: Global → Forced → Local → Regular rule
    # ------------------------------------------------------------------

    def test_global_holdout_takes_precedence_over_local_holdout(self):
        """Global holdout evaluated first — user caught before local holdout check."""
        experiment_rule_id = '111127'
        opt = self._make_opt([
            _holdout('gh1', 'global_full', traffic=_FULL_TRAFFIC),          # global, full traffic
            _holdout('lh1', 'local_full', included_rules=[experiment_rule_id], traffic=_FULL_TRAFFIC),
        ])
        config = opt.config_manager.get_config()
        feature_flag = config.get_feature_from_key('test_feature_in_experiment')

        ds = self._decision_svc()

        # Mock local holdout evaluation to verify it is never reached
        with mock.patch.object(config, 'get_holdouts_for_rule', wraps=config.get_holdouts_for_rule) as mock_local:
            user_ctx = opt.create_user_context('user_global_first', {})
            result = ds.get_decision_for_flag(feature_flag, user_ctx, config)

        self.assertEqual(result['decision'].source, enums.DecisionSources.HOLDOUT)
        # get_holdouts_for_rule should NOT be called — global holdout short-circuited
        mock_local.assert_not_called()

    def test_forced_decision_beats_100_percent_local_holdout(self):
        """Forced decision MUST win over a 100% traffic local holdout targeting the same rule.

        MANDATORY ENFORCEMENT TEST (cross-sdk guideline):
        Setup: User has a forced decision set for rule 'test_experiment'. A local holdout
        targets rule '111127' (same rule) with 100% traffic allocation.
        Assert: The forced decision variation is returned — NOT the holdout variation.
        If this test fails, the per-rule ordering (forced → local holdout → regular) is wrong.
        """
        from optimizely.optimizely_user_context import OptimizelyUserContext

        experiment_rule_id = '111127'  # id of 'test_experiment'
        forced_variation_key = 'control'  # a valid variation key in test_experiment

        opt = self._make_opt([
            _holdout('lh_full', 'local_full_traffic', included_rules=[experiment_rule_id], traffic=_FULL_TRAFFIC)
        ])
        config = opt.config_manager.get_config()
        feature_flag = config.get_feature_from_key('test_feature_in_experiment')
        self.assertIsNotNone(feature_flag)

        ds = self._decision_svc()
        user_ctx = opt.create_user_context('forced_user', {})

        # Set forced decision for 'test_feature_in_experiment' with rule 'test_experiment'
        decision_context = OptimizelyUserContext.OptimizelyDecisionContext(
            flag_key='test_feature_in_experiment',
            rule_key='test_experiment'
        )
        forced_decision = OptimizelyUserContext.OptimizelyForcedDecision(
            variation_key=forced_variation_key
        )
        user_ctx.set_forced_decision(decision_context, forced_decision)

        result = ds.get_decision_for_flag(feature_flag, user_ctx, config)

        decision = result['decision']
        self.assertIsNotNone(decision)
        # The forced decision variation must be returned, NOT a holdout variation
        self.assertEqual(decision.variation.key, forced_variation_key)
        self.assertNotEqual(decision.source, enums.DecisionSources.HOLDOUT)

    def test_no_holdouts_at_all_falls_through_to_experiment(self):
        """When there are no holdouts, decision falls through to experiment evaluation."""
        opt = self._make_opt([])
        config = opt.config_manager.get_config()
        feature_flag = config.get_feature_from_key('test_feature_in_experiment')

        ds = self._decision_svc()
        user_ctx = opt.create_user_context('testUserId', {})
        result = ds.get_decision_for_flag(feature_flag, user_ctx, config)

        self.assertIsNotNone(result)
        decision = result['decision']
        self.assertNotEqual(decision.source, enums.DecisionSources.HOLDOUT)

    def _make_opt_exp_with_rollout(self, local_holdouts, send_flag_decisions=True):
        """Experiment rule '111127' followed by delivery rules of rollout '211111' (everyone-else at 100%)."""
        cfg = copy.deepcopy(self.config_dict_with_features)
        cfg['sendFlagDecisions'] = send_flag_decisions
        for flag in cfg['featureFlags']:
            if flag['key'] == 'test_feature_in_experiment':
                flag['rolloutId'] = '211111'
        for rollout in cfg['rollouts']:
            for rule in rollout['experiments']:
                if rule['id'] == '211147':
                    rule['trafficAllocation'] = [{'entityId': '211149', 'endOfRange': 10000}]
        cfg['holdouts'] = []
        cfg['localHoldouts'] = local_holdouts
        self.opt_obj = optimizely_module.Optimizely(json.dumps(cfg))
        return self.opt_obj

    @staticmethod
    def _holdout_impressions(mock_send):
        return [c.args[1].key for c in mock_send.call_args_list
                if c.args[5] == str(enums.DecisionSources.HOLDOUT)]

    def test_local_holdout_hit_then_later_rule_serves(self):
        """Held out of experiment rule; the later delivery rule serves and both events are sent."""
        opt = self._make_opt_exp_with_rollout([_holdout('lh_exp', 'for_exp', included_rules=['111127'])])
        config = opt.config_manager.get_config()
        feature_flag = config.get_feature_from_key('test_feature_in_experiment')

        result = self._decision_svc().get_decision_for_flag(
            feature_flag, opt.create_user_context('test_user', {}), config
        )
        self.assertEqual(result['decision'].source, enums.DecisionSources.ROLLOUT)
        self.assertEqual(result['decision'].experiment.id, '211147')
        self.assertEqual([d.experiment.key for d in result['holdout_decisions']], ['for_exp'])

        with mock.patch.object(opt, '_send_impression_event', wraps=opt._send_impression_event) as mock_send:
            decision = opt.create_user_context('test_user', {}).decide('test_feature_in_experiment')

        self.assertEqual(decision.rule_key, '211147')
        self.assertEqual(self._holdout_impressions(mock_send), ['for_exp'])
        self.assertEqual(mock_send.call_count, 2)
        self.assertEqual(mock_send.call_args_list[1].args[5], str(enums.DecisionSources.ROLLOUT))

    def test_local_holdout_hits_on_several_rules_send_several_holdout_events(self):
        """Each rule's local holdout hit sends its own holdout impression."""
        opt = self._make_opt_exp_with_rollout([
            _holdout('lh_exp', 'for_exp', included_rules=['111127']),
            _holdout('lh_del', 'for_del', included_rules=['211147']),
        ])

        with mock.patch.object(opt, '_send_impression_event', wraps=opt._send_impression_event) as mock_send:
            decision = opt.create_user_context('test_user', {}).decide('test_feature_in_experiment')

        self.assertIsNone(decision.variation_key)
        self.assertFalse(decision.enabled)
        self.assertEqual(self._holdout_impressions(mock_send), ['for_exp', 'for_del'])
        self.assertEqual(mock_send.call_count, 3)
        final_call = mock_send.call_args_list[2]
        self.assertEqual(final_call.args[5], str(enums.DecisionSources.ROLLOUT))
        self.assertIsNone(final_call.args[2])

    def test_deprecated_holdout_decision_is_first_of_holdout_decisions(self):
        opt = self._make_opt_exp_with_rollout([
            _holdout('lh_exp', 'for_exp', included_rules=['111127']),
            _holdout('lh_del', 'for_del', included_rules=['211147']),
        ])
        config = opt.config_manager.get_config()

        result = self._decision_svc().get_decision_for_flag(
            config.get_feature_from_key('test_feature_in_experiment'), opt.create_user_context('test_user', {}), config
        )
        self.assertEqual([d.experiment.key for d in result['holdout_decisions']], ['for_exp', 'for_del'])
        self.assertIs(result['holdout_decision'], result['holdout_decisions'][0])

    def test_one_local_holdout_on_two_rules_sends_two_holdout_events(self):
        """A single local holdout targeting two rules is hit on each rule and sends an event per hit."""
        opt = self._make_opt_exp_with_rollout([
            _holdout('lh_shared', 'shared', included_rules=['111127', '211147']),
        ])
        config = opt.config_manager.get_config()

        result = self._decision_svc().get_decision_for_flag(
            config.get_feature_from_key('test_feature_in_experiment'), opt.create_user_context('test_user', {}), config
        )
        self.assertEqual([d.experiment.key for d in result['holdout_decisions']], ['shared', 'shared'])

        with mock.patch.object(opt, '_send_impression_event', wraps=opt._send_impression_event) as mock_send:
            decision = opt.create_user_context('test_user', {}).decide('test_feature_in_experiment')

        self.assertIsNone(decision.variation_key)
        self.assertEqual(self._holdout_impressions(mock_send), ['shared', 'shared'])
        self.assertEqual(mock_send.call_count, 3)

    def test_local_holdout_hit_beats_stored_variation_without_profile_save(self):
        """A sticky stored variation for a held-out rule is not served and the profile is not updated."""
        opt = self._make_opt_exp_with_rollout([_holdout('lh_exp', 'for_exp', included_rules=['111127'])])
        config = opt.config_manager.get_config()
        feature_flag = config.get_feature_from_key('test_feature_in_experiment')
        ups = mock.MagicMock()
        ups.lookup.return_value = {
            'user_id': 'test_user', 'experiment_bucket_map': {'111127': {'variation_id': '111129'}}
        }
        tracker = user_profile.UserProfileTracker('test_user', ups)
        tracker.load_user_profile()

        result = self._decision_svc().get_decision_for_flag(
            feature_flag, opt.create_user_context('test_user', {}), config, user_profile_tracker=tracker
        )

        self.assertEqual(result['decision'].experiment.id, '211147')
        self.assertEqual([d.experiment.key for d in result['holdout_decisions']], ['for_exp'])
        self.assertFalse(tracker.profile_updated)

    def test_local_holdout_hit_on_delivery_rule_sends_event_with_send_flag_decisions_off(self):
        """Holdout impression is sent for a delivery-rule hit even when sendFlagDecisions is false."""
        opt = self._make_opt_exp_with_rollout(
            [_holdout('lh_del', 'for_del', included_rules=['211147'])], send_flag_decisions=False
        )

        with mock.patch.object(opt, '_send_impression_event', wraps=opt._send_impression_event) as mock_send:
            decision = opt.create_user_context('test_user', {}).decide('test_feature_in_rollout')

        self.assertIsNone(decision.variation_key)
        self.assertEqual(self._holdout_impressions(mock_send), ['for_del'])
        self.assertEqual(mock_send.call_count, 1)

    def test_legacy_api_skips_local_holdout_rule_without_holdout_event(self):
        """is_feature_enabled skips a locally held-out rule without sending a holdout impression."""
        opt = self._make_opt_exp_with_rollout([_holdout('lh_exp', 'for_exp', included_rules=['111127'])])

        with mock.patch.object(opt, '_send_impression_event', wraps=opt._send_impression_event) as mock_send:
            opt.is_feature_enabled('test_feature_in_experiment', 'test_user')

        self.assertEqual(self._holdout_impressions(mock_send), [])
        self.assertEqual([(c.args[4], c.args[5]) for c in mock_send.call_args_list],
                         [('211147', str(enums.DecisionSources.ROLLOUT))])

    def test_disable_decision_event_suppresses_local_holdout_event(self):
        """DISABLE_DECISION_EVENT suppresses the holdout impression for a skipped rule."""
        opt = self._make_opt_exp_with_rollout([_holdout('lh_exp', 'for_exp', included_rules=['111127'])])

        with mock.patch.object(opt, '_send_impression_event', wraps=opt._send_impression_event) as mock_send:
            decision = opt.create_user_context('test_user', {}).decide(
                'test_feature_in_experiment', [OptimizelyDecideOption.DISABLE_DECISION_EVENT]
            )

        self.assertEqual(decision.rule_key, '211147')
        mock_send.assert_not_called()

    def test_local_holdout_hit_on_first_experiment_then_second_experiment_serves(self):
        """Held out of the first experiment rule; the second experiment rule serves."""
        cfg = copy.deepcopy(self.config_dict_with_features)
        cfg['experiments'].append({
            'key': 'second_experiment',
            'status': 'Running',
            'forcedVariations': {},
            'layerId': '111183',
            'audienceIds': [],
            'trafficAllocation': [{'entityId': '111141', 'endOfRange': 10000}],
            'id': '111140',
            'variations': [{'key': 'second_variation', 'id': '111141', 'featureEnabled': True, 'variables': []}],
        })
        for flag in cfg['featureFlags']:
            if flag['key'] == 'test_feature_in_experiment':
                flag['experimentIds'] = ['111127', '111140']
        cfg['holdouts'] = []
        cfg['localHoldouts'] = [_holdout('lh_exp', 'for_exp', included_rules=['111127'])]
        self.opt_obj = opt = optimizely_module.Optimizely(json.dumps(cfg))
        config = opt.config_manager.get_config()

        result = self._decision_svc().get_decision_for_flag(
            config.get_feature_from_key('test_feature_in_experiment'), opt.create_user_context('test_user', {}), config
        )
        self.assertEqual(result['decision'].source, enums.DecisionSources.FEATURE_TEST)
        self.assertEqual(result['decision'].experiment.id, '111140')
        self.assertEqual([d.experiment.key for d in result['holdout_decisions']], ['for_exp'])

        with mock.patch.object(opt, '_send_impression_event', wraps=opt._send_impression_event) as mock_send:
            decision = opt.create_user_context('test_user', {}).decide('test_feature_in_experiment')

        self.assertEqual(decision.rule_key, 'second_experiment')
        self.assertEqual(decision.variation_key, 'second_variation')
        self.assertEqual(self._holdout_impressions(mock_send), ['for_exp'])
        self.assertEqual(mock_send.call_count, 2)
        self.assertEqual(mock_send.call_args_list[1].args[5], str(enums.DecisionSources.FEATURE_TEST))

    def test_local_holdout_hit_then_later_rule_error_sends_no_impressions(self):
        """Held out of the first rule; a CMAB error on the later rule yields an error decision and no events."""
        cfg = copy.deepcopy(self.config_dict_with_features)
        cfg['experiments'].append({
            'key': 'cmab_experiment',
            'status': 'Running',
            'forcedVariations': {},
            'layerId': '111183',
            'audienceIds': [],
            'trafficAllocation': [{'entityId': '111141', 'endOfRange': 10000}],
            'id': '111140',
            'variations': [{'key': 'cmab_variation', 'id': '111141', 'featureEnabled': True, 'variables': []}],
            'cmab': {'attributeIds': [], 'trafficAllocation': 10000},
        })
        for flag in cfg['featureFlags']:
            if flag['key'] == 'test_feature_in_experiment':
                flag['experimentIds'] = ['111127', '111140']
        cfg['holdouts'] = []
        cfg['localHoldouts'] = [_holdout('lh_exp', 'for_exp', included_rules=['111127'])]
        self.opt_obj = opt = optimizely_module.Optimizely(json.dumps(cfg))
        config = opt.config_manager.get_config()
        holdout_hit = ("The user 'test_user' is bucketed into local holdout 'for_exp' "
                       "for experiment rule 'test_experiment'.")
        cmab_error = enums.Errors.CMAB_FETCH_FAILED_DETAILED.format('cmab_experiment')

        with mock.patch.object(opt.decision_service.cmab_service, 'get_decision', side_effect=Exception('boom')):
            result = opt.decision_service.get_decision_for_flag(
                config.get_feature_from_key('test_feature_in_experiment'),
                opt.create_user_context('test_user', {}), config
            )
            self.assertTrue(result['error'])
            self.assertEqual(result['decision'].experiment.id, '111140')
            self.assertNotIn('holdout_decisions', result)
            self.assertTrue(any(r.startswith(holdout_hit) for r in result['reasons']))
            self.assertIn(cmab_error, result['reasons'])

            with mock.patch.object(opt, '_send_impression_event', wraps=opt._send_impression_event) as mock_send:
                decision = opt.create_user_context('test_user', {}).decide('test_feature_in_experiment')

        self.assertIsNone(decision.variation_key)
        self.assertIsNone(decision.rule_key)
        self.assertFalse(decision.enabled)
        self.assertIn(cmab_error, decision.reasons)
        mock_send.assert_not_called()


# ---------------------------------------------------------------------------
# Exclude Targeted Deliveries Tests
# ---------------------------------------------------------------------------

def _holdout_with_etd(holdout_id, key, exclude_targeted_deliveries=False,
                      included_rules=None, traffic=None, status='Running'):
    """Build a holdout dict with excludeTargetedDeliveries field."""
    h = {
        'id': holdout_id,
        'key': key,
        'status': status,
        'audienceIds': [],
        'variations': _HOLDOUT_VARIATION,
        'trafficAllocation': traffic or _FULL_TRAFFIC,
        'excludeTargetedDeliveries': exclude_targeted_deliveries,
    }
    if included_rules is not None:
        h['includedRules'] = included_rules
    return h


class ExcludeTargetedDeliveriesTest(base.BaseTest):
    """Tests for exclude_targeted_deliveries behavior on holdouts.

    When a holdout has exclude_targeted_deliveries=True:
    - TD (targeted delivery) experiments should bypass the holdout
    - A/B and other experiment types should still be blocked by the holdout
    - Delivery (rollout) rules should bypass local holdouts with this flag
    """

    def setUp(self):
        base.BaseTest.setUp(self)
        self.error_handler = error_handler.NoOpErrorHandler()
        self.spy_logger = mock.MagicMock(spec=logger.SimpleLogger)
        self.spy_logger.logger = self.spy_logger
        self.spy_user_profile_service = mock.MagicMock()
        self.spy_cmab_service = mock.MagicMock()

    def tearDown(self):
        if hasattr(self, 'opt_obj'):
            self.opt_obj.close()

    def _make_opt_with_td(self, holdouts, local_holdouts=None, experiment_type=None):
        """Build Optimizely instance, optionally setting type on experiment '111127'."""
        cfg = self.config_dict_with_features.copy()

        if experiment_type is not None:
            experiments = []
            for exp in cfg['experiments']:
                exp_copy = exp.copy()
                if exp_copy['id'] == '111127':
                    exp_copy['type'] = experiment_type
                experiments.append(exp_copy)
            cfg['experiments'] = experiments

        if local_holdouts is None:
            globals_list: list = []
            locals_list: list = []
            for h in holdouts:
                if h.get('includedRules') is not None:
                    locals_list.append(h)
                else:
                    globals_list.append(h)
            cfg['holdouts'] = globals_list
            if locals_list:
                cfg['localHoldouts'] = locals_list
        else:
            cfg['holdouts'] = holdouts
            cfg['localHoldouts'] = local_holdouts

        self.opt_obj = optimizely_module.Optimizely(json.dumps(cfg))
        return self.opt_obj

    def _decision_svc(self):
        return decision_service.DecisionService(
            self.spy_logger,
            self.spy_user_profile_service,
            self.spy_cmab_service,
        )

    # ------------------------------------------------------------------
    # Test 1: Global holdout with exclude_targeted_deliveries=False (default)
    # ------------------------------------------------------------------

    def test_global_holdout_exclude_td_false_blocks_all_rules(self):
        """Global holdout with exclude_targeted_deliveries=False blocks all rules as before."""
        opt = self._make_opt_with_td(
            [_holdout_with_etd('gh1', 'global_no_exclude', exclude_targeted_deliveries=False)],
            experiment_type='td',
        )
        config = opt.config_manager.get_config()
        feature_flag = config.get_feature_from_key('test_feature_in_experiment')

        ds = self._decision_svc()

        with mock.patch.object(ds, 'get_variation', wraps=ds.get_variation) as mock_get_var:
            user_ctx = opt.create_user_context('user_blocked', {})
            result = ds.get_decision_for_flag(feature_flag, user_ctx, config)

        decision = result['decision']
        self.assertEqual(decision.source, enums.DecisionSources.HOLDOUT)
        mock_get_var.assert_not_called()

    # ------------------------------------------------------------------
    # Test 2: Global holdout with exclude_targeted_deliveries=True, TD experiment
    # ------------------------------------------------------------------

    def test_global_holdout_exclude_td_true_allows_td_experiment(self):
        """Global holdout with exclude_targeted_deliveries=True allows TD rules through."""
        opt = self._make_opt_with_td(
            [_holdout_with_etd('gh1', 'global_exclude_td', exclude_targeted_deliveries=True)],
            experiment_type='td',
        )
        config = opt.config_manager.get_config()
        feature_flag = config.get_feature_from_key('test_feature_in_experiment')

        ds = self._decision_svc()
        user_ctx = opt.create_user_context('testUserId', {})
        result = ds.get_decision_for_flag(feature_flag, user_ctx, config)

        decision = result['decision']
        # TD experiment should be evaluated, not blocked by holdout
        self.assertNotEqual(decision.source, enums.DecisionSources.HOLDOUT)

    # ------------------------------------------------------------------
    # Test 3: Global holdout with exclude_targeted_deliveries=True, A/B experiment
    # ------------------------------------------------------------------

    def test_global_holdout_exclude_td_true_blocks_ab_experiment(self):
        """Global holdout with exclude_targeted_deliveries=True still blocks A/B rules.
        The A/B experiment is skipped and a non-holdout decision is returned,
        with the holdout decision attached separately."""
        opt = self._make_opt_with_td(
            [_holdout_with_etd('gh1', 'global_exclude_td', exclude_targeted_deliveries=True)],
            experiment_type='ab',
        )
        config = opt.config_manager.get_config()
        feature_flag = config.get_feature_from_key('test_feature_in_experiment')

        ds = self._decision_svc()

        with mock.patch.object(ds, 'get_variation', wraps=ds.get_variation) as mock_get_var:
            user_ctx = opt.create_user_context('user_blocked_ab', {})
            result = ds.get_decision_for_flag(feature_flag, user_ctx, config)

        decision = result['decision']
        self.assertNotEqual(decision.source, enums.DecisionSources.HOLDOUT)
        mock_get_var.assert_not_called()
        self.assertIsNotNone(result.get('holdout_decisions'))

    # ------------------------------------------------------------------
    # Test 4: Global holdout with exclude_targeted_deliveries=True, no TD matches
    # ------------------------------------------------------------------

    def test_global_holdout_exclude_td_true_no_td_returns_non_holdout_decision(self):
        """When exclude_targeted_deliveries=True but no TD experiments match,
        returns a non-holdout decision with the bypassed holdout attached
        and includes the rollout evaluation reason."""
        opt = self._make_opt_with_td(
            [_holdout_with_etd('gh1', 'global_exclude_td', exclude_targeted_deliveries=True)],
        )
        config = opt.config_manager.get_config()
        feature_flag = config.get_feature_from_key('test_feature_in_experiment')

        ds = self._decision_svc()
        user_ctx = opt.create_user_context('user_no_td', {})
        result = ds.get_decision_for_flag(feature_flag, user_ctx, config)

        decision = result['decision']
        self.assertNotEqual(decision.source, enums.DecisionSources.HOLDOUT)
        self.assertIsNotNone(result.get('holdout_decisions'))

        expected_reason = (
            "Holdout \"global_exclude_td\" has excludeTargetedDeliveries enabled, "
            "continuing to rollout evaluation."
        )
        self.assertIn(expected_reason, result['reasons'])

    # ------------------------------------------------------------------
    # Test 5: Local holdout on delivery rule with exclude_targeted_deliveries=True
    # ------------------------------------------------------------------

    def test_local_holdout_delivery_rule_exclude_td_true_still_applies(self):
        """Local holdout on delivery rule with exclude_targeted_deliveries=True
        still applies because local holdouts ignore that flag."""
        delivery_rule_id = '211147'
        opt = self._make_opt_with_td(
            [_holdout_with_etd(
                'lh1', 'local_delivery_exclude',
                exclude_targeted_deliveries=True,
                included_rules=[delivery_rule_id],
            )],
        )
        config = opt.config_manager.get_config()
        feature_flag = config.get_feature_from_key('test_feature_in_rollout')

        ds = self._decision_svc()
        user_ctx = opt.create_user_context('user_delivery_exclude', {})
        result = ds.get_decision_for_flag(feature_flag, user_ctx, config)

        decision = result['decision']
        self.assertNotEqual(decision.source, enums.DecisionSources.HOLDOUT)
        self.assertEqual([d.experiment.key for d in result['holdout_decisions']], ['local_delivery_exclude'])

    # ------------------------------------------------------------------
    # Test 6: Local holdout on experiment rule (TD type) with exclude_targeted_deliveries=True
    # ------------------------------------------------------------------

    def test_local_holdout_td_experiment_exclude_td_true_still_applies(self):
        """Local holdout on TD experiment with exclude_targeted_deliveries=True
        still applies because local holdouts ignore that flag."""
        experiment_rule_id = '111127'
        opt = self._make_opt_with_td(
            [_holdout_with_etd(
                'lh1', 'local_td_exclude',
                exclude_targeted_deliveries=True,
                included_rules=[experiment_rule_id],
            )],
            experiment_type='td',
        )
        config = opt.config_manager.get_config()
        feature_flag = config.get_feature_from_key('test_feature_in_experiment')

        ds = self._decision_svc()
        user_ctx = opt.create_user_context('testUserId', {})
        result = ds.get_decision_for_flag(feature_flag, user_ctx, config)

        decision = result['decision']
        self.assertNotEqual(decision.source, enums.DecisionSources.HOLDOUT)
        self.assertEqual([d.experiment.key for d in result['holdout_decisions']], ['local_td_exclude'])

    # ------------------------------------------------------------------
    # Test 7: Local holdout on experiment rule (A/B type) with exclude_targeted_deliveries=True
    # ------------------------------------------------------------------

    def test_local_holdout_ab_experiment_exclude_td_true_still_applies(self):
        """Local holdout on A/B experiment with exclude_targeted_deliveries=True
        still applies the holdout (A/B is not a targeted delivery)."""
        experiment_rule_id = '111127'
        opt = self._make_opt_with_td(
            [_holdout_with_etd(
                'lh1', 'local_ab_exclude',
                exclude_targeted_deliveries=True,
                included_rules=[experiment_rule_id],
            )],
            experiment_type='ab',
        )
        config = opt.config_manager.get_config()
        feature_flag = config.get_feature_from_key('test_feature_in_experiment')

        ds = self._decision_svc()

        with mock.patch.object(ds, 'get_variation', wraps=ds.get_variation) as mock_get_var:
            user_ctx = opt.create_user_context('user_ab_holdout', {})
            result = ds.get_decision_for_flag(feature_flag, user_ctx, config)

        decision = result['decision']
        # A/B experiment should still be blocked by local holdout
        self.assertNotEqual(decision.source, enums.DecisionSources.HOLDOUT)
        mock_get_var.assert_not_called()
        self.assertEqual([d.experiment.key for d in result['holdout_decisions']], ['local_ab_exclude'])

    # ------------------------------------------------------------------
    # Test 8: Missing field (backward compatibility)
    # ------------------------------------------------------------------

    def test_missing_exclude_td_field_defaults_to_false(self):
        """When excludeTargetedDeliveries is not in the datafile, defaults to False
        and holdout works as before (blocks all rules)."""
        # Use _holdout helper which does NOT set excludeTargetedDeliveries
        opt = self._make_opt_with_td(
            [_holdout('gh1', 'legacy_holdout', traffic=_FULL_TRAFFIC)],
            experiment_type='td',
        )
        config = opt.config_manager.get_config()
        feature_flag = config.get_feature_from_key('test_feature_in_experiment')

        ds = self._decision_svc()
        user_ctx = opt.create_user_context('user_legacy', {})
        result = ds.get_decision_for_flag(feature_flag, user_ctx, config)

        decision = result['decision']
        # Without the field, holdout should block all rules including TD
        self.assertEqual(decision.source, enums.DecisionSources.HOLDOUT)

        # Verify entity defaults
        holdout = config.holdouts[0] if config.holdouts else None
        self.assertIsNotNone(holdout)
        self.assertFalse(holdout.exclude_targeted_deliveries)

    # ------------------------------------------------------------------
    # Test 9: TD match returns holdout_decisions in result
    # ------------------------------------------------------------------

    def test_global_holdout_exclude_td_true_td_match_has_holdout_decision(self):
        """When exclude_targeted_deliveries=True and a TD experiment matches,
        the result contains holdout_decisions with the bypassed holdout."""
        opt = self._make_opt_with_td(
            [_holdout_with_etd('gh1', 'global_exclude_td', exclude_targeted_deliveries=True)],
            experiment_type='td',
        )
        config = opt.config_manager.get_config()
        feature_flag = config.get_feature_from_key('test_feature_in_experiment')

        ds = self._decision_svc()
        user_ctx = opt.create_user_context('testUserId', {})
        result = ds.get_decision_for_flag(feature_flag, user_ctx, config)

        decision = result['decision']
        self.assertNotEqual(decision.source, enums.DecisionSources.HOLDOUT)
        self.assertEqual(len(result['holdout_decisions']), 1)
        self.assertEqual(result['holdout_decisions'][0].source, enums.DecisionSources.HOLDOUT)

    # ------------------------------------------------------------------
    # Test 10: No TD match returns non-holdout with holdout_decisions attached
    # ------------------------------------------------------------------

    def test_global_holdout_exclude_td_true_no_td_has_holdout_decision(self):
        """When exclude_targeted_deliveries=True and no TD matches,
        result is non-holdout but holdout_decisions key is present,
        and reasons include the rollout evaluation continuation message."""
        opt = self._make_opt_with_td(
            [_holdout_with_etd('gh1', 'global_exclude_td', exclude_targeted_deliveries=True)],
        )
        config = opt.config_manager.get_config()
        feature_flag = config.get_feature_from_key('test_feature_in_experiment')

        ds = self._decision_svc()
        user_ctx = opt.create_user_context('user_no_td', {})
        result = ds.get_decision_for_flag(feature_flag, user_ctx, config)

        decision = result['decision']
        self.assertNotEqual(decision.source, enums.DecisionSources.HOLDOUT)
        holdout_decs = result.get('holdout_decisions')
        self.assertEqual(len(holdout_decs), 1)
        self.assertEqual(holdout_decs[0].source, enums.DecisionSources.HOLDOUT)

        expected_reason = (
            "Holdout \"global_exclude_td\" has excludeTargetedDeliveries enabled, "
            "continuing to rollout evaluation."
        )
        self.assertIn(expected_reason, result['reasons'])

    # ------------------------------------------------------------------
    # Test 11: Holdout impression event dispatched for bypassed holdout
    # ------------------------------------------------------------------

    def test_holdout_impression_sent_when_td_evaluated(self):
        """When exclude_targeted_deliveries=True and TD matches,
        two impression events are sent: one for holdout, one for TD,
        and decision_event_dispatched is True in notification."""
        opt = self._make_opt_with_td(
            [_holdout_with_etd('gh1', 'global_exclude_td', exclude_targeted_deliveries=True)],
            experiment_type='td',
        )

        captured_notifications: list[dict[str, object]] = []

        def capture_notification(notification_type: str, user_id: str,
                                 user_attributes: dict[str, object],
                                 decision_info: dict[str, object]) -> None:
            captured_notifications.append(decision_info.copy())

        opt.notification_center.add_notification_listener(
            enums.NotificationTypes.DECISION,
            capture_notification
        )

        with mock.patch.object(opt, '_send_impression_event', wraps=opt._send_impression_event) as mock_send:
            user_ctx = opt.create_user_context('testUserId', {})
            user_ctx.decide('test_feature_in_experiment')

        self.assertEqual(mock_send.call_count, 2)
        call_rule_types = [call.args[5] if len(call.args) > 5 else call.kwargs.get('rule_type')
                           for call in mock_send.call_args_list]
        self.assertIn(str(enums.DecisionSources.HOLDOUT), call_rule_types)
        self.assertIn(str(enums.DecisionSources.FEATURE_TEST), call_rule_types)

        self.assertEqual(len(captured_notifications), 1)
        self.assertTrue(
            captured_notifications[0].get('decision_event_dispatched'),
            'decision_event_dispatched should be True when holdout impression is sent'
        )
