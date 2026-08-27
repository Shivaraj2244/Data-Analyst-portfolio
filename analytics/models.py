from django.db import models
from data_management.models import UploadedDataset

class SalesRecord(models.Model):
    dataset = models.ForeignKey(UploadedDataset, on_delete=models.CASCADE, related_name='sales_records')
    order_id = models.CharField(max_length=100)
    order_date = models.DateField()
    category = models.CharField(max_length=100)
    sub_category = models.CharField(max_length=100)
    product_name = models.CharField(max_length=255)
    sales = models.DecimalField(max_digits=12, decimal_places=2)
    quantity = models.IntegerField()
    discount = models.DecimalField(max_digits=5, decimal_places=2, default=0.0)
    profit = models.DecimalField(max_digits=12, decimal_places=2)
    region = models.CharField(max_length=100)
    customer_segment = models.CharField(max_length=100)

    def __str__(self):
        return f"{self.order_id} - {self.product_name[:30]} (${self.sales})"
