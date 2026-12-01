import os
import unittest
from unittest.mock import patch, Mock
from ai_report_service import AIReportError, generate_ai_insights


class AIReportTests(unittest.TestCase):
    def setUp(self):
        self.report = {'period':'weekly', 'start_date':'2026-11-25','end_date':'2026-12-01', 'total_events':2, 'open_events':1, 'resolved_events':1, 'excluded_test_events':3, 'by_equipment':[{'equipment':'helmet','count':2}], 'zone_checks':[{'site':'Private site','zone':'Private zone','issues':['Boundary is not configured.']}], 'recent_events':[{'camera_name':'Private camera'}]}
    def test_missing_key(self):
        with patch.dict(os.environ, {'OPENAI_API_KEY':''}):
            with self.assertRaises(AIReportError): generate_ai_insights(self.report)
    def test_sends_only_anonymized_aggregates(self):
        response = Mock()
        response.json.return_value = {'output':[{'type':'message','content':[{'type':'output_text','text':'Review the helmet events.'}]}]}
        with patch.dict(os.environ, {'OPENAI_API_KEY':'test-key'}), patch('ai_report_service.requests.post', return_value=response) as post:
            self.assertEqual(generate_ai_insights(self.report), 'Review the helmet events.')
        payload = post.call_args.kwargs['json']
        self.assertTrue(payload['store'] is False)
        self.assertNotIn('Private', payload['input'])
        self.assertIn('"helmet": 2', payload['input'])
    def test_upstream_failure_is_redacted(self):
        import requests
        with patch.dict(os.environ, {'OPENAI_API_KEY':'test-key'}), patch('ai_report_service.requests.post', side_effect=requests.Timeout('secret')):
            with self.assertRaises(AIReportError) as ctx: generate_ai_insights(self.report)
        self.assertNotIn('secret', str(ctx.exception))
