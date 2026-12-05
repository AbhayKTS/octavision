import os
import unittest
from unittest.mock import Mock, patch
import requests
from ai_report_service import AIReportError, generate_gemini_insights
import app

class GeminiReportTests(unittest.TestCase):
    def setUp(self):
        self.report={'period':'weekly','start_date':'2026-11-01','end_date':'2026-11-07','total_events':2,
                     'open_events':1,'resolved_events':1,'excluded_test_events':3,'by_equipment':[{'equipment':'helmet','count':2}],
                     'zone_checks':[{'site':'Secret Site','zone':'Secret Zone','issues':['Boundary is not configured.']}],
                     'recent_events':[{'camera_name':'Secret Camera'}],'previous_period':{'total_events':1},
                     'evidence_references':{'linked':1,'missing':1}}
    def test_sends_only_whitelisted_aggregates(self):
        response=Mock(); response.json.return_value={'candidates':[{'content':{'parts':[{'text':'Review alerts.'}]}}]}
        with patch.dict(os.environ, {'GEMINI_API_KEY':'test-key','OCTAVISION_GEMINI_MODEL':'gemini-2.5-flash'}), patch('ai_report_service.requests.post',return_value=response) as post:
            self.assertEqual(generate_gemini_insights(self.report),'Review alerts.')
        payload=post.call_args.kwargs['json']
        self.assertNotIn('Secret', str(payload))
        self.assertEqual(post.call_args.kwargs['headers']['x-goog-api-key'], 'test-key')
        self.assertFalse(post.call_args.kwargs['allow_redirects'])
        self.assertEqual(post.call_args.kwargs['timeout'],30)
    def test_failures_are_redacted_and_missing_key(self):
        with patch.dict(os.environ, {'GEMINI_API_KEY':''}):
            with self.assertRaises(AIReportError): generate_gemini_insights(self.report)
        with patch.dict(os.environ, {'GEMINI_API_KEY':'test-key'}), patch('ai_report_service.requests.post', side_effect=requests.Timeout('test-key')):
            with self.assertRaises(AIReportError) as exc: generate_gemini_insights(self.report)
            self.assertNotIn('test-key',str(exc.exception))
    def test_invalid_model_is_rejected_before_network(self):
        with patch.dict(os.environ, {'GEMINI_API_KEY':'test-key', 'OCTAVISION_GEMINI_MODEL':'../wrong'}), patch('ai_report_service.requests.post') as post:
            with self.assertRaises(AIReportError): generate_gemini_insights(self.report)
            post.assert_not_called()
    def test_local_only_blocks_google(self):
        with patch.dict(os.environ, {'OCTAVISION_LOCAL_ONLY':'1','OCTAVISION_ALLOW_GEMINI':'0'}), patch.object(app, 'generate_gemini_insights') as gemini:
            response=app.app.test_client().post('/api/reports/gemini-insights',json={'period':'weekly'})
        self.assertEqual(response.status_code,403)
        gemini.assert_not_called()

    def test_gemini_opt_in_does_not_enable_openai(self):
        with patch.dict(os.environ, {'OCTAVISION_LOCAL_ONLY':'1','OCTAVISION_ALLOW_GEMINI':'1'}), patch.object(app, 'dbconn') as db, patch.object(app, 'generate_report', return_value=self.report), patch.object(app, 'generate_gemini_insights', return_value='Detailed report') as gemini:
            db.return_value.__enter__.return_value = object()
            client=app.app.test_client()
            response=client.post('/api/reports/gemini-insights',json={'period':'daily'})
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.get_json()['insights'],'Detailed report')
            gemini.assert_called_once()
            self.assertEqual(client.post('/api/reports/ai-insights',json={}).status_code,403)
