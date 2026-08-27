from django.test import TestCase
from django.urls import reverse
from django.core.files.uploadedfile import SimpleUploadedFile
from .models import UploadedDataset, DatasetRecord
from .services import clean_and_process_csv
import os

class DataManagementPipelineTests(TestCase):
    def setUp(self):
        # Create directories if needed, though files are virtual in memory
        self.upload_url = reverse('data_management:upload')
        self.list_url = reverse('data_management:dataset_list')

    def test_upload_page_renders(self):
        """Verify upload page forms display correctly."""
        response = self.client.get(self.upload_url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'data_management/upload.html')

    def test_invalid_file_extension(self):
        """Upload of a non-CSV format should raise a form validation error."""
        file_data = SimpleUploadedFile("dataset.txt", b"order_id,sales\nCA-1,10.5", content_type="text/plain")
        response = self.client.post(self.upload_url, {'file': file_data})
        self.assertEqual(response.status_code, 302)  # Should redirect back to upload page
        
        # Verify no files are processed
        self.assertEqual(UploadedDataset.objects.count(), 0)

    def test_empty_csv_file_validation(self):
        """Uploading an empty CSV should trigger a pipeline processing failure."""
        empty_file = SimpleUploadedFile("empty.csv", b"", content_type="text/csv")
        response = self.client.post(self.upload_url, {'file': empty_file})
        
        self.assertEqual(UploadedDataset.objects.count(), 1)
        dataset = UploadedDataset.objects.first()
        self.assertEqual(dataset.status, 'FAILED')
        self.assertIn("empty", dataset.error_message.lower())

    def test_file_size_limit_validation(self):
        """Uploading a file exceeding the 10MB size limit should raise an error immediately."""
        # 11MB file in-memory representation
        large_content = b"a" * (11 * 1024 * 1024)
        large_file = SimpleUploadedFile("huge.csv", large_content, content_type="text/csv")
        response = self.client.post(self.upload_url, {'file': large_file})
        
        self.assertEqual(response.status_code, 302)
        # Verify no database objects are created
        self.assertEqual(UploadedDataset.objects.count(), 0)

    def test_data_cleaning_pipeline(self):
        """Verify that duplicates are removed, empty columns are dropped, types are detected, and nulls imputed."""
        # Define CSV with:
        # - duplicates (row 1 and 2 are identical)
        # - completely empty column (empty_col)
        # - missing values in price (numerical), date (date), category (categorical)
        csv_content = (
            "order_id,order_date,price,category,empty_col\n"
            "1001,2026-08-01,15.50,Technology,\n"
            "1001,2026-08-01,15.50,Technology,\n"  # Duplicate row
            "1002,,12.00,Furniture,\n"             # Missing date
            "1003,2026-08-03,,Office Supplies,\n"  # Missing numerical
            "1004,2026-08-04,10.00,,\n"             # Missing categorical
        )
        
        csv_file = SimpleUploadedFile("pipeline_test.csv", csv_content.encode('utf-8'), content_type="text/csv")
        
        # Save model instance
        dataset = UploadedDataset.objects.create(
            file=csv_file,
            filename=csv_file.name
        )
        
        # Execute pipeline
        success = clean_and_process_csv(dataset.id)
        self.assertTrue(success)
        
        # Reload model
        dataset.refresh_from_db()
        
        # Verify status
        self.assertEqual(dataset.status, 'CLEANED')
        
        # Verify summary stats
        self.assertEqual(dataset.original_row_count, 5)
        self.assertEqual(dataset.cleaned_row_count, 4)  # 5 original - 1 duplicate = 4 cleaned
        self.assertEqual(dataset.duplicates_removed, 1)
        self.assertEqual(dataset.column_count, 4)       # 'empty_col' should be dropped
        
        # Verify columns type classification
        self.assertIn('price', dataset.numerical_columns)
        self.assertIn('order_date', dataset.date_columns)
        self.assertIn('category', dataset.categorical_columns)
        self.assertIn('order_id', dataset.identifier_columns) # id string
        self.assertNotIn('empty_col', dataset.headers)
        
        # Check missing values before
        self.assertEqual(dataset.missing_before['empty_col'], 5)
        self.assertEqual(dataset.missing_before['price'], 1)
        self.assertEqual(dataset.missing_before['order_date'], 1)
        self.assertEqual(dataset.missing_before['category'], 1)
        
        # Check missing values after are all 0
        for col, count in dataset.missing_after.items():
            self.assertEqual(count, 0)
            
        # Verify generic record storage
        records = DatasetRecord.objects.filter(dataset=dataset)
        self.assertEqual(records.count(), 4)
        
        # Verify missing value imputation values
        # Row 3 (index 3) price was null, should be filled with median price (13.75 - median of 15.5 and 12.0, or 10.0)
        # Numerical values in this test are 15.5, 12.0, 10.0. Median is 12.0
        row_3 = records.get(row_index=3).data
        self.assertEqual(float(row_3['price']), 12.0)
        
        # Row 4 (index 4) category was null, should be filled with 'Unknown'
        row_4 = records.get(row_index=4).data
        self.assertEqual(row_4['category'], 'Unknown')
        
        # Clean up files created during test
        if dataset.file and os.path.exists(dataset.file.path):
            os.remove(dataset.file.path)
