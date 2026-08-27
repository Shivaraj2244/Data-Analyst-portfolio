from django.db import models

class UploadedDataset(models.Model):
    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('PROCESSING', 'Processing'),
        ('CLEANED', 'Cleaned/Processed'),
        ('FAILED', 'Failed'),
    ]

    file = models.FileField(upload_to='datasets/')
    filename = models.CharField(max_length=255)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    row_count = models.IntegerField(null=True, blank=True)
    column_count = models.IntegerField(null=True, blank=True)
    processing_log = models.TextField(null=True, blank=True)
    error_message = models.TextField(null=True, blank=True)

    # Prompt 2 metadata columns
    original_row_count = models.IntegerField(null=True, blank=True)
    cleaned_row_count = models.IntegerField(null=True, blank=True)
    duplicates_removed = models.IntegerField(null=True, blank=True)
    missing_before = models.JSONField(null=True, blank=True)
    missing_after = models.JSONField(null=True, blank=True)
    numerical_columns = models.JSONField(null=True, blank=True)
    categorical_columns = models.JSONField(null=True, blank=True)
    date_columns = models.JSONField(null=True, blank=True)
    identifier_columns = models.JSONField(null=True, blank=True)
    headers = models.JSONField(null=True, blank=True)
    preview_data = models.JSONField(null=True, blank=True)

    def __str__(self):
        return f"{self.filename} ({self.status}) - {self.uploaded_at.strftime('%Y-%m-%d %H:%M')}"


class DatasetRecord(models.Model):
    dataset = models.ForeignKey(UploadedDataset, on_delete=models.CASCADE, related_name='records')
    row_index = models.IntegerField()
    data = models.JSONField()

    def __str__(self):
        return f"Record {self.row_index} for {self.dataset.filename}"
