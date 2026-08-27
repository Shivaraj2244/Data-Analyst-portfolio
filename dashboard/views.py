from django.views.generic import TemplateView
from django.core.paginator import Paginator
from data_management.models import UploadedDataset, DatasetRecord
from data_management.services import get_dataset_mapping, is_currency_applicable

class DashboardIndexView(TemplateView):
    """
    Renders the primary executive dashboard. Supports server-side paginated tables
    and filter options for both SalesRecord schemas and generic DatasetRecord schemas.
    Implements dynamic display currency configuration.
    """
    template_name = 'dashboard/index.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        
        # 1. Fetch active dataset
        dataset_id = self.request.GET.get('dataset_id')
        if not dataset_id:
            latest_ds = UploadedDataset.objects.filter(status='CLEANED').order_by('-uploaded_at').first()
            dataset_id = latest_ds.id if latest_ds else None
            
        context['active_dataset_id'] = dataset_id
        context['datasets'] = UploadedDataset.objects.filter(status='CLEANED').order_by('-uploaded_at')
        context['is_currency_applicable'] = False

        # 2. Configure Dynamic Currency Mapping
        currency_code = self.request.GET.get('currency', 'INR')
        if currency_code not in ['INR', 'USD', 'EUR', 'GBP']:
            currency_code = 'INR'
        
        CURRENCY_SYMBOLS = {
            'INR': '₹',
            'USD': '$',
            'EUR': '€',
            'GBP': '£'
        }
        context['currency_code'] = currency_code
        context['currency_symbol'] = CURRENCY_SYMBOLS[currency_code]
        
        if dataset_id:
            try:
                dataset = UploadedDataset.objects.get(id=dataset_id)
                context['active_dataset'] = dataset
                context['is_currency_applicable'] = is_currency_applicable(dataset)
                context['is_generic_dataset'] = True

                # Always use the generic DatasetRecord table. This keeps the
                # selected dataset, table, filters, KPIs and charts in sync
                # and prevents legacy SalesRecord rows from leaking into
                # unrelated datasets.
                records_list = DatasetRecord.objects.filter(dataset=dataset)

                mappings = get_dataset_mapping(dataset)
                context['sales_col'] = mappings.get('sales_col')
                context['profit_col'] = mappings.get('profit_col')

                region_col = mappings.get('region_col')
                category_col = mappings.get('category_col')

                # Apply dynamic JSON filters using the dataset's own schema.
                for col in dataset.categorical_columns or []:
                    val = self.request.GET.get(col)
                    if not val:
                        if col == region_col:
                            val = self.request.GET.get('region')
                        elif col == category_col:
                            val = self.request.GET.get('category')
                    if val and val != 'all':
                        records_list = records_list.filter(**{f'data__{col}': val})
                        if col == region_col:
                            context['selected_region'] = val
                        elif col == category_col:
                            context['selected_category'] = val

                # Search the first useful text column.
                search_col = None
                for h in dataset.headers or []:
                    if any(kw in h.lower() for kw in ['product', 'item', 'name', 'category', 'description', 'student']):
                        search_col = h
                        break

                search = self.request.GET.get('search')
                if search and search_col:
                    records_list = records_list.filter(**{f'data__{search_col}__icontains': search})
                    context['search_query'] = search

                records_list = records_list.order_by('-row_index')

                # Populate generic filter dropdowns from this dataset only.
                all_records = DatasetRecord.objects.filter(dataset=dataset)
                all_regions = set()
                all_cats = set()
                for r in all_records:
                    if region_col:
                        value = r.data.get(region_col)
                        if value is not None and str(value).strip():
                            all_regions.add(str(value).strip())
                    if category_col:
                        value = r.data.get(category_col)
                        if value is not None and str(value).strip():
                            all_cats.add(str(value).strip())

                context['regions'] = sorted(all_regions)
                context['categories'] = sorted(all_cats)

                paginator = Paginator(records_list, 10)
                page_obj = paginator.get_page(self.request.GET.get('page'))
                context['page_obj'] = page_obj
                context['total_records'] = records_list.count()

            except UploadedDataset.DoesNotExist:
                context['active_dataset'] = None
                context['page_obj'] = None
                context['total_records'] = 0
                context['regions'] = []
                context['categories'] = []
        else:
            context['active_dataset'] = None
            context['page_obj'] = None
            context['total_records'] = 0
            context['regions'] = []
            context['categories'] = []

        return context
