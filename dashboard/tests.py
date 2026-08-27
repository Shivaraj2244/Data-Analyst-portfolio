from django.test import TestCase
from django.urls import reverse
from data_management.models import UploadedDataset

class DashboardCurrencyTests(TestCase):
    def setUp(self):
        # Create a mock dataset to allow active rendering
        self.dataset = UploadedDataset.objects.create(
            filename='sample_sales.csv',
            status='CLEANED',
            row_count=10,
            column_count=8,
            headers=['order_id', 'order_date', 'category', 'product_name', 'region', 'customer_segment', 'sales', 'profit'],
            numerical_columns=['sales', 'profit'],
            categorical_columns=['order_id', 'category', 'product_name', 'region', 'customer_segment'],
            date_columns=['order_date']
        )

    def test_dashboard_default_currency_inr(self):
        """Test that the dashboard defaults to INR display currency."""
        url = reverse('dashboard:index')
        response = self.client.get(url)
        
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['currency_code'], 'INR')
        self.assertEqual(response.context['currency_symbol'], '₹')

    def test_dashboard_select_usd(self):
        """Test that passing currency=USD updates the context symbol to $."""
        url = reverse('dashboard:index')
        response = self.client.get(url, {'currency': 'USD'})
        
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['currency_code'], 'USD')
        self.assertEqual(response.context['currency_symbol'], '$')

    def test_dashboard_select_eur(self):
        """Test that passing currency=EUR updates the context symbol to €."""
        url = reverse('dashboard:index')
        response = self.client.get(url, {'currency': 'EUR'})
        
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['currency_code'], 'EUR')
        self.assertEqual(response.context['currency_symbol'], '€')

    def test_dashboard_select_gbp(self):
        """Test that passing currency=GBP updates the context symbol to £."""
        url = reverse('dashboard:index')
        response = self.client.get(url, {'currency': 'GBP'})
        
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['currency_code'], 'GBP')
        self.assertEqual(response.context['currency_symbol'], '£')

    def test_dashboard_invalid_currency_fallback(self):
        """Test that an unsupported currency query parameter falls back to INR."""
        url = reverse('dashboard:index')
        response = self.client.get(url, {'currency': 'CAD'}) # Canadian Dollar (unsupported)
        
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['currency_code'], 'INR')
        self.assertEqual(response.context['currency_symbol'], '₹')
