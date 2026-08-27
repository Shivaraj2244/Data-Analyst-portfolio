from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APITestCase
from data_management.models import UploadedDataset, DatasetRecord
from .models import SalesRecord
import datetime

class AnalyticsAPITests(APITestCase):
    def setUp(self):
        # Create a mock dataset
        self.dataset = UploadedDataset.objects.create(
            filename='sales_catalog.csv',
            status='CLEANED',
            row_count=2,
            column_count=11
        )
        
        # Create mock transactional records
        SalesRecord.objects.create(
            dataset=self.dataset,
            order_id='CA-1',
            order_date=datetime.date(2026, 8, 1),
            category='Technology',
            sub_category='Phones',
            product_name='Phone A',
            sales=100.00,
            quantity=2,
            discount=0.00,
            profit=20.00,
            region='West',
            customer_segment='Consumer'
        )
        
        SalesRecord.objects.create(
            dataset=self.dataset,
            order_id='CA-2',
            order_date=datetime.date(2026, 8, 2),
            category='Furniture',
            sub_category='Chairs',
            product_name='Chair B',
            sales=200.00,
            quantity=1,
            discount=0.10,
            profit=30.00,
            region='East',
            customer_segment='Corporate'
        )

    def test_dashboard_api_returns_correct_aggregates(self):
        """Test that the analytics API returns the correct KPI calculations and structural keys."""
        url = reverse('analytics:dashboard_data_api')
        response = self.client.get(url, {'dataset_id': self.dataset.id})
        
        self.assertEqual(response.status_code, 200)
        
        data = response.json()
        
        # Assert KPI keys exist and contain accurate sums
        self.assertIn('kpis', data)
        self.assertEqual(data['kpis']['total_sales'], 300.00)
        self.assertEqual(data['kpis']['total_profit'], 50.00)
        self.assertEqual(data['kpis']['profit_margin'], 16.67) # (50 / 300) * 100
        self.assertEqual(data['kpis']['total_orders'], 2)
        self.assertEqual(data['kpis']['quantity_sold'], 3)
        
        # Assert structural lists for ChartJS data mapping exist
        self.assertIn('monthly_trend', data)
        self.assertIn('category_data', data)
        self.assertIn('region_data', data)
        self.assertIn('segment_data', data)
        self.assertIn('filters', data)
        
        # Verify dynamic filter options are extracted
        filters = data['filters']
        self.assertIn('West', filters['regions'])
        self.assertIn('East', filters['regions'])
        self.assertIn('Technology', filters['categories'])
        self.assertIn('Furniture', filters['categories'])

    def test_dashboard_api_filtering(self):
        """Test that the analytics API respects the region filter."""
        url = reverse('analytics:dashboard_data_api')
        response = self.client.get(url, {
            'dataset_id': self.dataset.id,
            'region': 'West'
        })
        
        self.assertEqual(response.status_code, 200)
        data = response.json()
        
        # West has CA-1 which has sales=100 and profit=20
        self.assertEqual(data['kpis']['total_sales'], 100.00)
        self.assertEqual(data['kpis']['total_profit'], 20.00)
        self.assertEqual(data['kpis']['total_orders'], 1)

    def test_dashboard_api_non_sales_schema_fallback(self):
        """Test that the analytics API dynamically handles a completely different non-Sales dataset."""
        # Create non-Sales dataset
        generic_dataset = UploadedDataset.objects.create(
            filename='student_grades.csv',
            status='CLEANED',
            row_count=2,
            column_count=4,
            headers=['Student ID', 'Math Grade', 'Location', 'Student Category'],
            numerical_columns=['Math Grade'],
            categorical_columns=['Student ID', 'Location', 'Student Category'],
            date_columns=[]
        )
        
        # Create mock records
        DatasetRecord.objects.create(
            dataset=generic_dataset,
            row_index=1,
            data={'Student ID': '101', 'Math Grade': '85.0', 'Location': 'North', 'Student Category': 'Advanced'}
        )
        DatasetRecord.objects.create(
            dataset=generic_dataset,
            row_index=2,
            data={'Student ID': '102', 'Math Grade': '95.0', 'Location': 'South', 'Student Category': 'Regular'}
        )
        
        url = reverse('analytics:dashboard_data_api')
        response = self.client.get(url, {'dataset_id': generic_dataset.id})
        
        self.assertEqual(response.status_code, 200)
        data = response.json()
        
        # Verify sales/profit are unavailable because student dataset has no sales/profit keywords
        self.assertIsNone(data['kpis']['total_sales'])
        self.assertIsNone(data['kpis']['total_profit'])
        self.assertIsNone(data['kpis']['profit_margin'])
        
        # Student ID contains 'id' so order_col maps to 'Student ID'. We have 2 unique Student IDs
        self.assertEqual(data['kpis']['total_orders'], 2)
        
        # No date columns, so monthly_trend is empty
        self.assertEqual(data['monthly_trend'], [])
        
        # Location maps to region
        self.assertEqual(len(data['region_data']), 2)
        self.assertEqual(data['region_data'][0]['region'], 'North')
        self.assertEqual(data['region_data'][0]['sales'], 1.0) # frequency count fallback
        
        # Student Category maps to category
        self.assertEqual(len(data['category_data']), 2)
        self.assertEqual(data['category_data'][0]['category'], 'Advanced')
        self.assertEqual(data['category_data'][0]['sales'], 1.0) # frequency count fallback

    def test_new_analytics_endpoints(self):
        """Test all 6 new dynamic analytics REST API endpoints."""
        generic_dataset = UploadedDataset.objects.create(
            filename='school_stats.csv',
            status='CLEANED',
            row_count=2,
            column_count=5,
            headers=['ID', 'Score', 'Location', 'Subject', 'Exam Date'],
            numerical_columns=['Score'],
            categorical_columns=['Location', 'Subject'],
            date_columns=['Exam Date'],
            identifier_columns=['ID']
        )
        
        DatasetRecord.objects.create(
            dataset=generic_dataset,
            row_index=1,
            data={'ID': '1', 'Score': 90.0, 'Location': 'West', 'Subject': 'Math', 'Exam Date': '2026-08-01'}
        )
        DatasetRecord.objects.create(
            dataset=generic_dataset,
            row_index=2,
            data={'ID': '2', 'Score': 80.0, 'Location': 'East', 'Subject': 'Science', 'Exam Date': '2026-08-05'}
        )

        # 1. Dataset Summary API
        url = reverse('analytics:dataset_summary_api')
        res = self.client.get(url, {'dataset_id': generic_dataset.id})
        self.assertEqual(res.status_code, 200)
        summary = res.json()
        self.assertEqual(summary['filename'], 'school_stats.csv')
        self.assertEqual(summary['row_count'], 2)
        self.assertIn('ID', summary['identifier_columns'])
        self.assertNotIn('ID', summary['categorical_columns'])
        self.assertNotIn('ID', summary['numerical_columns'])

        # 2. KPIs API
        url = reverse('analytics:kpis_api')
        res = self.client.get(url, {'dataset_id': generic_dataset.id})
        self.assertEqual(res.status_code, 200)
        kpis = res.json()['kpis']
        self.assertEqual(len(kpis), 2)  # ID (Orders/Transactions) + Average Score
        self.assertEqual(kpis[0]['label'], 'Total Records')
        self.assertEqual(kpis[1]['label'], 'Average Score')
        self.assertEqual(kpis[1]['value'], 85.0)

        # 3. Numerical Stats API
        url = reverse('analytics:numerical_stats_api')
        res = self.client.get(url, {'dataset_id': generic_dataset.id})
        self.assertEqual(res.status_code, 200)
        payload = res.json()
        self.assertNotIn('ID', payload['stats'])
        stats = payload['stats']['Score']
        self.assertEqual(stats['count'], 2)
        self.assertEqual(stats['mean'], 85.0)
        self.assertEqual(stats['min'], 80.0)
        self.assertEqual(stats['max'], 90.0)

        # 4. Categorical Stats API
        url = reverse('analytics:categorical_stats_api')
        res = self.client.get(url, {'dataset_id': generic_dataset.id})
        self.assertEqual(res.status_code, 200)
        payload = res.json()
        self.assertNotIn('ID', payload['stats'])
        c_stats = payload['stats']
        self.assertIn('Location', c_stats)
        self.assertEqual(c_stats['Location']['unique_count'], 2)

        # 5. Correlation Matrix API
        url = reverse('analytics:correlation_matrix_api')
        res = self.client.get(url, {'dataset_id': generic_dataset.id})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['correlation_matrix'], {})

        # 6. Time Series API
        url = reverse('analytics:time_series_api')
        res = self.client.get(url, {'dataset_id': generic_dataset.id})
        self.assertEqual(res.status_code, 200)
        self.assertIn('Exam Date', res.json()['time_series'])
        self.assertEqual(res.json()['time_series']['Exam Date'][0]['month'], '2026-08')

    def test_automatic_insights_api(self):
        """Test the dedicated insights API endpoint and dynamic generation logic."""
        dataset = UploadedDataset.objects.create(
            filename='grades.csv',
            status='CLEANED',
            row_count=3,
            column_count=5,
            headers=['ID', 'Name', 'Math', 'English', 'Exam Date'],
            numerical_columns=['Math', 'English'],
            categorical_columns=['Name'],
            date_columns=['Exam Date'],
            identifier_columns=['ID'],
            missing_before={'Math': 1, 'English': 0}
        )

        DatasetRecord.objects.create(
            dataset=dataset,
            row_index=1,
            data={'ID': '1', 'Name': 'Alice', 'Math': 90.0, 'English': 85.0, 'Exam Date': '2026-08-01'}
        )
        DatasetRecord.objects.create(
            dataset=dataset,
            row_index=2,
            data={'ID': '2', 'Name': 'Bob', 'Math': 80.0, 'English': 75.0, 'Exam Date': '2026-08-02'}
        )
        DatasetRecord.objects.create(
            dataset=dataset,
            row_index=3,
            data={'ID': '3', 'Name': 'Charlie', 'Math': 70.0, 'English': 95.0, 'Exam Date': '2026-08-03'}
        )

        # 1. Test dedicated endpoint
        url = reverse('analytics:dataset_insights_api')
        res = self.client.get(url, {'dataset_id': dataset.id})
        self.assertEqual(res.status_code, 200)
        data = res.json()
        
        self.assertIn('insights', data)
        insights = data['insights']
        
        # Verify dataset metadata insight exists
        dataset_insight = next(item for item in insights if item['type'] == 'dataset')
        self.assertEqual(dataset_insight['title'], 'Dataset Summary')
        self.assertIn('3 records', dataset_insight['message'])
        self.assertIn('Math: 1', dataset_insight['message'])
        
        # Verify numerical insight for highest average exists (English average is 85.0, Math is 80.0)
        highest_avg_insight = next(item for item in insights if item['title'] == 'Highest Average')
        self.assertEqual(highest_avg_insight['value'], 85.0) # English is 85.0
        self.assertIn('English', highest_avg_insight['message'])
        
        # Verify categorical insight exists (Name should have 3 unique categories since we created 3 different names)
        # Wait, since name has 100% uniqueness it is treated as identifier under ID logic if processed during upload.
        # But here we explicitly defined categorical_columns=['Name'], and generate_automatic_insights uses that!
        name_insight = next(item for item in insights if item['type'] == 'categorical')
        self.assertEqual(name_insight['value'], 3)
        self.assertIn('Name', name_insight['message'])
        
        # Verify correlation insight
        corr_insight = next(item for item in insights if item['type'] == 'correlation')
        self.assertIsNotNone(corr_insight)
        
        # Verify date insight
        date_insight = next(item for item in insights if item['type'] == 'date')
        self.assertEqual(date_insight['value'], 2) # 2 days range between 2026-08-01 and 2026-08-03
        self.assertIn('Exam Date', date_insight['message'])

        # 2. Test dashboard data API returns insights too
        dashboard_url = reverse('analytics:dashboard_data_api')
        res_dash = self.client.get(dashboard_url, {'dataset_id': dataset.id})
        self.assertEqual(res_dash.status_code, 200)
        self.assertIn('insights', res_dash.json())
        self.assertTrue(len(res_dash.json()['insights']) > 0)


class ReportExportAPITests(APITestCase):
    def setUp(self):
        # 1. Mock Sales Dataset
        self.sales_dataset = UploadedDataset.objects.create(
            filename='customer_shopping_behavior.csv',
            status='CLEANED',
            row_count=2,
            column_count=11
        )
        SalesRecord.objects.create(
            dataset=self.sales_dataset,
            order_id='CA-1',
            order_date=datetime.date(2026, 8, 1),
            category='Technology',
            sub_category='Phones',
            product_name='Phone A',
            sales=100.00,
            quantity=2,
            discount=0.00,
            profit=20.00,
            region='West',
            customer_segment='Consumer'
        )
        
        # 2. Mock Student Dataset
        self.student_dataset = UploadedDataset.objects.create(
            filename='student_marks_analytics.csv',
            status='CLEANED',
            row_count=2,
            column_count=4,
            headers=['Student ID', 'Math Grade', 'Location', 'Student Category'],
            numerical_columns=['Math Grade'],
            categorical_columns=['Student ID', 'Location', 'Student Category'],
            date_columns=[]
        )
        DatasetRecord.objects.create(
            dataset=self.student_dataset,
            row_index=1,
            data={'Student ID': '101', 'Math Grade': '85.0', 'Location': 'North', 'Student Category': 'Advanced'}
        )
        DatasetRecord.objects.create(
            dataset=self.student_dataset,
            row_index=2,
            data={'Student ID': '102', 'Math Grade': '95.0', 'Location': 'South', 'Student Category': 'Regular'}
        )

    def test_export_report_sales_dataset_pdf(self):
        """Test exporting a PDF report for a Sales schema dataset."""
        url = reverse('analytics:export_report_api')
        response = self.client.get(url, {'dataset_id': self.sales_dataset.id})
        
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertIn('attachment', response['Content-Disposition'])
        self.assertIn('customer_shopping_behavior.csv', response['Content-Disposition'])
        
        # Verify it has PDF header bytes
        self.assertTrue(response.content.startswith(b'%PDF'))

    def test_export_report_student_dataset_pdf(self):
        """Test exporting a PDF report for a generic Student schema dataset."""
        url = reverse('analytics:export_report_api')
        response = self.client.get(url, {'dataset_id': self.student_dataset.id})
        
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertIn('attachment', response['Content-Disposition'])
        self.assertIn('student_marks_analytics.csv', response['Content-Disposition'])
        
        # Verify it has PDF header bytes
        self.assertTrue(response.content.startswith(b'%PDF'))

    def test_export_report_missing_dataset_id(self):
        """Test that requesting export without dataset_id returns 400 Bad Request."""
        url = reverse('analytics:export_report_api')
        response = self.client.get(url)
        
        self.assertEqual(response.status_code, 400)
        self.assertIn('error', response.json())

    def test_export_report_nonexistent_dataset(self):
        """Test that requesting export for nonexistent dataset returns 404 Not Found."""
        url = reverse('analytics:export_report_api')
        response = self.client.get(url, {'dataset_id': 99999})
        
        self.assertEqual(response.status_code, 404)
        self.assertIn('error', response.json())


