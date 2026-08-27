from django.shortcuts import render, redirect, get_object_or_404
from django.views import View
from django.views.generic import ListView, DetailView, DeleteView
from django.urls import reverse_lazy
from django.contrib import messages
from .models import UploadedDataset
from .services import clean_and_process_csv

class DatasetListView(ListView):
    model = UploadedDataset
    template_name = 'data_management/dataset_list.html'
    context_object_name = 'datasets'
    ordering = ['-uploaded_at']

class DatasetUploadView(View):
    def get(self, request):
        return render(request, 'data_management/upload.html')

    def post(self, request):
        if 'file' not in request.FILES:
            messages.error(request, 'No file uploaded. Please select a valid CSV file.')
            return redirect('data_management:upload')
            
        csv_file = request.FILES['file']
        
        # 1. Enforce file size limit (10MB)
        MAX_SIZE = 10 * 1024 * 1024  # 10MB
        if csv_file.size > MAX_SIZE:
            messages.error(request, f"File size exceeds the limit of 10MB (actual: {csv_file.size / 1024 / 1024:.2f} MB).")
            return redirect('data_management:upload')

        # 2. Verify file extension
        if not csv_file.name.lower().endswith('.csv'):
            messages.error(request, 'Unsupported file format. Only CSV datasets are allowed.')
            return redirect('data_management:upload')
            
        dataset = UploadedDataset.objects.create(
            file=csv_file,
            filename=csv_file.name
        )
        
        # 3. Trigger cleaning pipeline and handle failures
        success = clean_and_process_csv(dataset.id)
        # Fetch updated record
        dataset.refresh_from_db()
        
        if success:
            messages.success(request, f"Dataset '{csv_file.name}' processed and imported successfully!")
            return redirect('data_management:dataset_detail', pk=dataset.id)
        else:
            err_log = dataset.error_message or "Unknown parsing error."
            messages.error(request, f"Processing failed: {err_log}")
            return redirect('data_management:dataset_detail', pk=dataset.id)

class DatasetDetailView(DetailView):
    model = UploadedDataset
    template_name = 'data_management/dataset_detail.html'
    context_object_name = 'dataset'

class DatasetDeleteView(DeleteView):
    model = UploadedDataset
    template_name = 'data_management/dataset_confirm_delete.html'
    success_url = reverse_lazy('data_management:dataset_list')

    def post(self, request, *args, **kwargs):
        dataset = self.get_object()
        messages.success(request, f"Dataset '{dataset.filename}' has been removed from the catalog.")
        return super().post(request, *args, **kwargs)
