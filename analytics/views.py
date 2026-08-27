from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.db.models import Sum, Count
from django.db.models.functions import TruncMonth
from .models import SalesRecord
from data_management.models import UploadedDataset, DatasetRecord
from data_management.services import get_dataset_mapping, is_currency_applicable

# ReportLab and IO imports for PDF generation
from io import BytesIO
from django.http import HttpResponse
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors

# Import Pandas services functions
from .services import (
    load_dataset_as_df,
    calculate_numerical_stats,
    calculate_categorical_stats,
    calculate_correlations,
    calculate_time_series_data,
    generate_dynamic_kpis,
    generate_automatic_insights
)

class DashboardDataAPI(APIView):
    """
    REST API that performs dynamic ORM aggregates if Sales schema is matched,
    otherwise falls back to generic Python-based aggregation on JSON columns.
    Exposes a unified dynamic 'kpis_list' for the dynamic frontend adapter.
    """
    def get(self, request):
        dataset_id = request.query_params.get('dataset_id')
        if not dataset_id:
            latest_ds = UploadedDataset.objects.filter(status='CLEANED').order_by('-uploaded_at').first()
            dataset_id = latest_ds.id if latest_ds else None
            
        if not dataset_id:
            return Response(self._get_empty_response())
            
        try:
            dataset = UploadedDataset.objects.get(id=dataset_id)
        except UploadedDataset.DoesNotExist:
            return Response(self._get_empty_response())

        # A dataset that failed processing (or hasn't finished yet) has no
        # headers/columns to build a response from, so fall back to the
        # empty response instead of crashing.
        if dataset.status != 'CLEANED':
            return Response(self._get_empty_response())

        # The dashboard is dataset-driven. Always build the response from
        # DatasetRecord for the selected dataset so legacy SalesRecord rows
        # can never cause another dataset's schema/data to appear.
        return self._get_generic_dataset_response(dataset, request)

    def _get_empty_response(self):
        return {
            'kpis': {
                'total_sales': None,
                'total_profit': None,
                'profit_margin': None,
                'total_orders': 0,
                'quantity_sold': 0
            },
            'kpis_list': [],
            'monthly_trend': [],
            'category_data': [],
            'region_data': [],
            'segment_data': [],
            'filters': {
                'datasets': list(UploadedDataset.objects.filter(status='CLEANED').values('id', 'filename')),
                'regions': [],
                'categories': [],
                'active_dataset_id': None,
                'mappings': {}
            }
        }

    def _get_sales_db_response(self, dataset, request):
        queryset = SalesRecord.objects.filter(dataset=dataset)
        
        # Apply filters
        region = request.query_params.get('region')
        if region and region != 'all':
            queryset = queryset.filter(region=region)
            
        category = request.query_params.get('category')
        if category and category != 'all':
            queryset = queryset.filter(category=category)
            
        # Run aggregates
        kpi_aggregates = queryset.aggregate(
            total_sales=Sum('sales'),
            total_profit=Sum('profit'),
            quantity_sold=Sum('quantity'),
            total_orders=Count('order_id', distinct=True)
        )
        
        total_sales = float(kpi_aggregates['total_sales'] or 0.0)
        total_profit = float(kpi_aggregates['total_profit'] or 0.0)
        quantity_sold = int(kpi_aggregates['quantity_sold'] or 0)
        total_orders = int(kpi_aggregates['total_orders'] or 0)
        profit_margin = (total_profit / total_sales * 100) if total_sales > 0 else 0.0
        
        # Monthly trends
        monthly_trend_qs = queryset.annotate(
            month=TruncMonth('order_date')
        ).values('month').annotate(
            sales=Sum('sales'),
            profit=Sum('profit')
        ).order_by('month')
        
        monthly_trend = [{
            'month': item['month'].strftime('%Y-%m') if item['month'] else 'Unknown',
            'sales': float(item['sales'] or 0.0),
            'profit': float(item['profit'] or 0.0)
        } for item in monthly_trend_qs]
        
        # Category breakdown
        category_qs = queryset.values('category').annotate(
            sales=Sum('sales'),
            profit=Sum('profit')
        ).order_by('-sales')
        
        category_data = [{
            'category': item['category'],
            'sales': float(item['sales'] or 0.0),
            'profit': float(item['profit'] or 0.0)
        } for item in category_qs]
        
        # Regional breakdown
        region_qs = queryset.values('region').annotate(
            sales=Sum('sales'),
            profit=Sum('profit')
        ).order_by('-sales')
        
        region_data = [{
            'region': item['region'],
            'sales': float(item['sales'] or 0.0),
            'profit': float(item['profit'] or 0.0)
        } for item in region_qs]
        
        # Segment breakdown
        segment_qs = queryset.values('customer_segment').annotate(
            sales=Sum('sales'),
            quantity=Sum('quantity')
        ).order_by('-sales')
        
        segment_data = [{
            'segment': item['customer_segment'],
            'sales': float(item['sales'] or 0.0),
            'quantity': int(item['quantity'] or 0)
        } for item in segment_qs]
        
        # Calculate numerical stats and correlations on DataFrame
        import pandas as pd
        values_list = list(queryset.values('sales', 'profit', 'quantity', 'discount', 'region', 'category', 'customer_segment', 'order_date', 'order_id'))
        df = pd.DataFrame(values_list)
        for col in ['sales', 'profit', 'quantity', 'discount']:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors='coerce')
                
        # Build generic KPIs using Services helper
        kpis_list = generate_dynamic_kpis(df, dataset)

        numerical_cols = ['sales', 'profit', 'quantity', 'discount']
        numerical_stats = calculate_numerical_stats(df, numerical_cols)
        correlation_matrix = calculate_correlations(df, numerical_cols)

        # Generate distribution data for each categorical column in SalesRecord
        categorical_cols = ['region', 'category', 'customer_segment', 'sub_category']
        categorical_distributions = {}
        for col in categorical_cols:
            db_field = 'customer_segment' if col == 'customer_segment' else col
            grouped = queryset.values(db_field).annotate(
                value=Sum('sales')
            ).order_by('-value')[:10]
            categorical_distributions[col] = [
                {'key': item[db_field], 'value': float(item['value'] or 0.0)}
                for item in grouped
            ]

        # Dropdowns
        all_regions = list(SalesRecord.objects.filter(dataset=dataset).values_list('region', flat=True).distinct().order_by('region'))
        all_categories = list(SalesRecord.objects.filter(dataset=dataset).values_list('category', flat=True).distinct().order_by('category'))
        all_segments = list(SalesRecord.objects.filter(dataset=dataset).values_list('customer_segment', flat=True).distinct().order_by('customer_segment'))
        all_sub_categories = list(SalesRecord.objects.filter(dataset=dataset).values_list('sub_category', flat=True).distinct().order_by('sub_category'))
        
        # Generate automatic insights
        insights = generate_automatic_insights(df, dataset)

        return Response({
            'is_currency_applicable': True,
            'kpis': {
                'total_sales': round(total_sales, 2),
                'total_profit': round(total_profit, 2),
                'profit_margin': round(profit_margin, 2),
                'total_orders': total_orders,
                'quantity_sold': quantity_sold
            },
            'kpis_list': kpis_list,
            'insights': insights,
            'monthly_trend': monthly_trend,
            'category_data': category_data,
            'region_data': region_data,
            'segment_data': segment_data,
            'numerical_stats': numerical_stats,
            'correlation_matrix': correlation_matrix,
            'categorical_distributions': categorical_distributions,
            'column_types': {
                'numerical_columns': ['sales', 'profit', 'quantity', 'discount'],
                'categorical_columns': ['region', 'category', 'customer_segment', 'sub_category'],
                'date_columns': ['order_date'],
                'identifier_columns': ['order_id']
            },
            'filters': {
                'datasets': list(UploadedDataset.objects.filter(status='CLEANED').values('id', 'filename')),
                'regions': all_regions,
                'categories': all_categories,
                'categorical_options': {
                    'region': all_regions,
                    'category': all_categories,
                    'customer_segment': all_segments,
                    'sub_category': all_sub_categories
                },
                'active_dataset_id': dataset.id,
                'mappings': get_dataset_mapping(dataset)
            }
        })

    def _get_generic_dataset_response(self, dataset, request):
        mappings = get_dataset_mapping(dataset)
        records = list(DatasetRecord.objects.filter(dataset=dataset))
        
        # Retrieve column mappings
        sales_col = mappings.get('sales_col')
        profit_col = mappings.get('profit_col')
        order_col = mappings.get('order_col')
        region_col = mappings.get('region_col')
        category_col = mappings.get('category_col')
        date_col = mappings.get('date_col')
        
        # Dynamic quantity column lookup
        quantity_col = None
        qty_keywords = ['quantity', 'qty', 'volume', 'units', 'count']
        for kw in qty_keywords:
            for h in dataset.headers:
                if kw in h.lower():
                    quantity_col = h
                    break
            if quantity_col:
                break
                
        # 1. Fetch available filters options
        all_regions = sorted(list(set(
            str(r.data.get(region_col)).strip() 
            for r in records 
            if region_col and r.data.get(region_col) is not None
        )))
        
        all_categories = sorted(list(set(
            str(r.data.get(category_col)).strip() 
            for r in records 
            if category_col and r.data.get(category_col) is not None
        )))
        
        # 2. Filter records dynamically based on all categorical columns in query parameters (with fallback to mappings)
        for col in dataset.categorical_columns or []:
            val = request.query_params.get(col)
            if not val:
                if col == region_col:
                    val = request.query_params.get('region')
                elif col == category_col:
                    val = request.query_params.get('category')
            if val and val != 'all':
                records = [r for r in records if str(r.data.get(col)).strip() == val]

        # 3. Calculate KPIs
        total_sales = 0.0
        has_sales = False
        if sales_col:
            try:
                total_sales = sum(float(str(r.data.get(sales_col) or 0.0).replace('$', '').replace(',', '').strip()) for r in records)
                has_sales = True
            except Exception:
                has_sales = False

        total_profit = 0.0
        has_profit = False
        if profit_col:
            try:
                total_profit = sum(float(str(r.data.get(profit_col) or 0.0).replace('$', '').replace(',', '').strip()) for r in records)
                has_profit = True
            except Exception:
                has_profit = False
                
        profit_margin = None
        if has_sales and has_profit and total_sales > 0:
            profit_margin = round((total_profit / total_sales) * 100, 2)
            
        unique_orders = set()
        if order_col:
            for r in records:
                val = r.data.get(order_col)
                if val is not None:
                    unique_orders.add(str(val))
            total_orders = len(unique_orders)
        else:
            total_orders = len(records)

        total_qty = 0
        if quantity_col:
            try:
                total_qty = sum(int(float(str(r.data.get(quantity_col) or 0).replace(',', '').strip())) for r in records)
            except Exception:
                total_qty = len(records)
        else:
            total_qty = len(records)

        # 4. Generate trend series data if date exists
        monthly_trend = []
        if date_col:
            trend_map = {}
            for r in records:
                date_str = r.data.get(date_col)
                if date_str:
                    try:
                        month_key = date_str[:7]
                        if len(month_key) == 7 and month_key[4] == '-':
                            if month_key not in trend_map:
                                trend_map[month_key] = {'sales': 0.0, 'profit': 0.0, 'count': 0}
                            
                            val_sales = float(str(r.data.get(sales_col) or 0.0).replace('$', '').replace(',', '')) if sales_col else 0.0
                            val_profit = float(str(r.data.get(profit_col) or 0.0).replace('$', '').replace(',', '')) if profit_col else 0.0
                            
                            trend_map[month_key]['sales'] += val_sales
                            trend_map[month_key]['profit'] += val_profit
                            trend_map[month_key]['count'] += 1
                    except Exception:
                        pass
                        
            for month in sorted(trend_map.keys()):
                monthly_trend.append({
                    'month': month,
                    'sales': round(trend_map[month]['sales'], 2),
                    'profit': round(trend_map[month]['profit'], 2),
                    'count': trend_map[month]['count']
                })

        # 5. Generate category breakdown data
        category_data = []
        if category_col:
            cat_map = {}
            for r in records:
                cat_val = str(r.data.get(category_col) or 'Unknown').strip()
                if cat_val not in cat_map:
                    cat_map[cat_val] = {'sales': 0.0, 'profit': 0.0}
                
                val_sales = 0.0
                if sales_col:
                    try:
                        val_sales = float(str(r.data.get(sales_col) or 0.0).replace('$', '').replace(',', ''))
                    except Exception:
                        val_sales = 1.0
                else:
                    val_sales = 1.0
                    
                val_profit = 0.0
                if profit_col:
                    try:
                        val_profit = float(str(r.data.get(profit_col) or 0.0).replace('$', '').replace(',', ''))
                    except Exception:
                        pass
                
                cat_map[cat_val]['sales'] += val_sales
                cat_map[cat_val]['profit'] += val_profit
                
            for cat in sorted(cat_map.keys(), key=lambda x: cat_map[x]['sales'], reverse=True):
                category_data.append({
                    'category': cat,
                    'sales': round(cat_map[cat]['sales'], 2),
                    'profit': round(cat_map[cat]['profit'], 2)
                })

        # 6. Generate regional performance breakdown
        region_data = []
        if region_col:
            reg_map = {}
            for r in records:
                reg_val = str(r.data.get(region_col) or 'Unknown').strip()
                if reg_val not in reg_map:
                    reg_map[reg_val] = {'sales': 0.0, 'profit': 0.0}
                    
                val_sales = 0.0
                if sales_col:
                    try:
                        val_sales = float(str(r.data.get(sales_col) or 0.0).replace('$', '').replace(',', ''))
                    except Exception:
                        val_sales = 1.0
                else:
                    val_sales = 1.0
                    
                val_profit = 0.0
                if profit_col:
                    try:
                        val_profit = float(str(r.data.get(profit_col) or 0.0).replace('$', '').replace(',', ''))
                    except Exception:
                        pass
                        
                reg_map[reg_val]['sales'] += val_sales
                reg_map[reg_val]['profit'] += val_profit
                
            for reg in sorted(reg_map.keys(), key=lambda x: reg_map[x]['sales'], reverse=True):
                region_data.append({
                    'region': reg,
                    'sales': round(reg_map[reg]['sales'], 2),
                    'profit': round(reg_map[reg]['profit'], 2)
                })

        # 7. Segment breakdown
        segment_data = []
        segment_col = None
        segment_keywords = ['segment', 'customer segment', 'gender', 'size', 'season', 'payment']
        for kw in segment_keywords:
            for h in dataset.headers:
                if kw in h.lower():
                    segment_col = h
                    break
            if segment_col:
                break
                
        if segment_col:
            seg_map = {}
            for r in records:
                seg_val = str(r.data.get(segment_col) or 'Unknown').strip()
                if seg_val not in seg_map:
                    seg_map[seg_val] = {'sales': 0.0, 'quantity': 0}
                    
                val_sales = 0.0
                if sales_col:
                    try:
                        val_sales = float(str(r.data.get(sales_col) or 0.0).replace('$', '').replace(',', ''))
                    except Exception:
                        val_sales = 1.0
                else:
                    val_sales = 1.0
                    
                val_qty = 1
                if quantity_col:
                    try:
                        val_qty = int(float(str(r.data.get(quantity_col) or 1).replace(',', '').strip()))
                    except Exception:
                        pass
                
                seg_map[seg_val]['sales'] += val_sales
                seg_map[seg_val]['quantity'] += val_qty
                
            for seg in sorted(seg_map.keys(), key=lambda x: seg_map[x]['sales'], reverse=True):
                segment_data.append({
                    'segment': seg,
                    'sales': round(seg_map[seg]['sales'], 2),
                    'quantity': seg_map[seg]['quantity']
                })

        # Build dynamic KPIs list using Pandas helper
        df = load_dataset_as_df(dataset)
        
        # Apply dynamic filters to DataFrame
        for col in dataset.categorical_columns or []:
            val = request.query_params.get(col)
            if not val:
                if col == region_col:
                    val = request.query_params.get('region')
                elif col == category_col:
                    val = request.query_params.get('category')
            if val and val != 'all' and col in df.columns:
                df = df[df[col].astype(str).str.strip() == val]
            
        kpis_list = generate_dynamic_kpis(df, dataset)

        id_cols = dataset.identifier_columns or []
        numerical_cols = [c for c in dataset.numerical_columns or [] if c not in id_cols]
        numerical_cols = [c for c in numerical_cols if not any(k in c.lower() for k in ['id', 'key', 'code', 'serial', 'number', 'no.', 'no_'])]
        numerical_stats = calculate_numerical_stats(df, numerical_cols)
        correlation_matrix = calculate_correlations(df, numerical_cols)

        # Collect unique options for each categorical column
        cat_cols = [c for c in dataset.categorical_columns or [] if c not in id_cols]
        categorical_options = {}
        for col in cat_cols:
            vals = sorted(list(set(
                str(r.data.get(col)).strip()
                for r in records
                if col in r.data and r.data.get(col) is not None
            )))
            categorical_options[col] = vals
            
        # Generate distribution data for each categorical column in generic dataset
        categorical_distributions = {}
        for col in cat_cols:
            if col in df.columns:
                if sales_col and sales_col in df.columns:
                    grouped = df.groupby(col)[sales_col].sum().reset_index()
                    grouped.columns = ['key', 'value']
                else:
                    grouped = df[col].value_counts().reset_index()
                    grouped.columns = ['key', 'value']
                grouped = grouped.sort_values(by='value', ascending=False).head(10)
                categorical_distributions[col] = [
                    {'key': str(row['key']), 'value': float(row['value'])}
                    for _, row in grouped.iterrows()
                ]

        # Generate automatic insights
        insights = generate_automatic_insights(df, dataset)

        return Response({
            'dataset': {
                'id': dataset.id,
                'filename': dataset.filename,
            },
            'is_currency_applicable': is_currency_applicable(dataset),
            'kpis': {
                'total_sales': round(total_sales, 2) if has_sales else None,
                'total_profit': round(total_profit, 2) if has_profit else None,
                'profit_margin': profit_margin,
                'total_orders': total_orders,
                'quantity_sold': total_qty
            },
            'kpis_list': kpis_list,
            'insights': insights,
            'monthly_trend': monthly_trend,
            'category_data': category_data,
            'region_data': region_data,
            'segment_data': segment_data,
            'numerical_stats': numerical_stats,
            'correlation_matrix': correlation_matrix,
            'categorical_distributions': categorical_distributions,
            'column_types': {
                'numerical_columns': [c for c in dataset.numerical_columns or [] if c not in id_cols],
                'categorical_columns': cat_cols,
                'date_columns': dataset.date_columns or [],
                'identifier_columns': id_cols
            },
            'filters': {
                'datasets': list(UploadedDataset.objects.filter(status='CLEANED').values('id', 'filename')),
                'regions': all_regions,
                'categories': all_categories,
                'categorical_options': categorical_options,
                'active_dataset_id': dataset.id,
                'mappings': mappings
            }
        })

# ==========================================
# 6 NEW DYNAMIC ANALYTICS ENDPOINTS (DRF)
# ==========================================

class DatasetSummaryAPI(APIView):
    """
    Returns general metadata of the dataset: filename, counts, headers, and column classifications.
    """
    def get(self, request):
        dataset_id = request.query_params.get('dataset_id')
        if not dataset_id:
            latest = UploadedDataset.objects.filter(status='CLEANED').order_by('-uploaded_at').first()
            dataset_id = latest.id if latest else None
            
        if not dataset_id:
            return Response({'error': 'No dataset available'}, status=status.HTTP_404_NOT_FOUND)
            
        try:
            dataset = UploadedDataset.objects.get(id=dataset_id)
        except UploadedDataset.DoesNotExist:
            return Response({'error': 'Dataset not found'}, status=status.HTTP_404_NOT_FOUND)
            
        id_cols = dataset.identifier_columns or []
        return Response({
            'id': dataset.id,
            'filename': dataset.filename,
            'uploaded_at': dataset.uploaded_at,
            'row_count': dataset.row_count,
            'column_count': dataset.column_count,
            'numerical_columns': [c for c in dataset.numerical_columns or [] if c not in id_cols],
            'categorical_columns': [c for c in dataset.categorical_columns or [] if c not in id_cols],
            'date_columns': dataset.date_columns or [],
            'identifier_columns': id_cols,
            'headers': dataset.headers or []
        })

class KPIsAPI(APIView):
    """
    Returns the dynamic KPIs array for the dataset.
    """
    def get(self, request):
        dataset_id = request.query_params.get('dataset_id')
        if not dataset_id:
            latest = UploadedDataset.objects.filter(status='CLEANED').order_by('-uploaded_at').first()
            dataset_id = latest.id if latest else None
            
        if not dataset_id:
            return Response({'error': 'No dataset available'}, status=status.HTTP_404_NOT_FOUND)
            
        try:
            dataset = UploadedDataset.objects.get(id=dataset_id)
        except UploadedDataset.DoesNotExist:
            return Response({'error': 'Dataset not found'}, status=status.HTTP_404_NOT_FOUND)
            
        df = load_dataset_as_df(dataset)
        kpis = generate_dynamic_kpis(df, dataset)
        return Response({'kpis': kpis})

class NumericalStatsAPI(APIView):
    """
    Returns statistical metrics (mean, median, min, max, count, std) for numerical columns.
    """
    def get(self, request):
        dataset_id = request.query_params.get('dataset_id')
        if not dataset_id:
            latest = UploadedDataset.objects.filter(status='CLEANED').order_by('-uploaded_at').first()
            dataset_id = latest.id if latest else None
            
        if not dataset_id:
            return Response({'error': 'No dataset available'}, status=status.HTTP_404_NOT_FOUND)
            
        try:
            dataset = UploadedDataset.objects.get(id=dataset_id)
        except UploadedDataset.DoesNotExist:
            return Response({'error': 'Dataset not found'}, status=status.HTTP_404_NOT_FOUND)
            
        df = load_dataset_as_df(dataset)
        id_cols = dataset.identifier_columns or []
        numerical_cols = [c for c in dataset.numerical_columns or [] if c not in id_cols]
        stats = calculate_numerical_stats(df, numerical_cols)
        return Response({'stats': stats})

class CategoricalStatsAPI(APIView):
    """
    Returns unique counts, top elements, and distributions for categorical columns.
    """
    def get(self, request):
        dataset_id = request.query_params.get('dataset_id')
        if not dataset_id:
            latest = UploadedDataset.objects.filter(status='CLEANED').order_by('-uploaded_at').first()
            dataset_id = latest.id if latest else None
            
        if not dataset_id:
            return Response({'error': 'No dataset available'}, status=status.HTTP_404_NOT_FOUND)
            
        try:
            dataset = UploadedDataset.objects.get(id=dataset_id)
        except UploadedDataset.DoesNotExist:
            return Response({'error': 'Dataset not found'}, status=status.HTTP_404_NOT_FOUND)
            
        df = load_dataset_as_df(dataset)
        id_cols = dataset.identifier_columns or []
        categorical_cols = [c for c in dataset.categorical_columns or [] if c not in id_cols]
        stats = calculate_categorical_stats(df, categorical_cols)
        return Response({'stats': stats})

class CorrelationMatrixAPI(APIView):
    """
    Returns Pearson correlation matrix values between numerical columns.
    """
    def get(self, request):
        dataset_id = request.query_params.get('dataset_id')
        if not dataset_id:
            latest = UploadedDataset.objects.filter(status='CLEANED').order_by('-uploaded_at').first()
            dataset_id = latest.id if latest else None
            
        if not dataset_id:
            return Response({'error': 'No dataset available'}, status=status.HTTP_404_NOT_FOUND)
            
        try:
            dataset = UploadedDataset.objects.get(id=dataset_id)
        except UploadedDataset.DoesNotExist:
            return Response({'error': 'Dataset not found'}, status=status.HTTP_404_NOT_FOUND)
            
        df = load_dataset_as_df(dataset)
        id_cols = dataset.identifier_columns or []
        numerical_cols = [c for c in dataset.numerical_columns or [] if c not in id_cols]
        matrix = calculate_correlations(df, numerical_cols)
        return Response({'correlation_matrix': matrix})

class TimeSeriesAPI(APIView):
    """
    Returns chronological monthly aggregates for the date dimensions.
    """
    def get(self, request):
        dataset_id = request.query_params.get('dataset_id')
        if not dataset_id:
            latest = UploadedDataset.objects.filter(status='CLEANED').order_by('-uploaded_at').first()
            dataset_id = latest.id if latest else None
            
        if not dataset_id:
            return Response({'error': 'No dataset available'}, status=status.HTTP_404_NOT_FOUND)
            
        try:
            dataset = UploadedDataset.objects.get(id=dataset_id)
        except UploadedDataset.DoesNotExist:
            return Response({'error': 'Dataset not found'}, status=status.HTTP_404_NOT_FOUND)
            
        df = load_dataset_as_df(dataset)
        mappings = get_dataset_mapping(dataset)
        date_cols = dataset.date_columns or []
        
        time_series = calculate_time_series_data(
            df, 
            date_cols, 
            sales_col=mappings.get('sales_col'), 
            profit_col=mappings.get('profit_col')
        )
        return Response({'time_series': time_series})

class DatasetInsightsAPI(APIView):
    """
    Dedicated API endpoint that returns automatic insights for the dataset.
    """
    def get(self, request):
        dataset_id = request.query_params.get('dataset_id')
        if not dataset_id:
            latest = UploadedDataset.objects.filter(status='CLEANED').order_by('-uploaded_at').first()
            dataset_id = latest.id if latest else None
            
        if not dataset_id:
            return Response({'error': 'No dataset available'}, status=status.HTTP_404_NOT_FOUND)
            
        try:
            dataset = UploadedDataset.objects.get(id=dataset_id)
        except UploadedDataset.DoesNotExist:
            return Response({'error': 'Dataset not found'}, status=status.HTTP_404_NOT_FOUND)
            
        use_sales_db = SalesRecord.objects.filter(dataset=dataset).exists()
        import pandas as pd
        if use_sales_db:
            queryset = SalesRecord.objects.filter(dataset=dataset)
            region = request.query_params.get('region')
            if region and region != 'all':
                queryset = queryset.filter(region=region)
            category = request.query_params.get('category')
            if category and category != 'all':
                queryset = queryset.filter(category=category)
                
            values_list = list(queryset.values('sales', 'profit', 'quantity', 'discount', 'region', 'category', 'customer_segment', 'order_date', 'order_id'))
            df = pd.DataFrame(values_list)
            for col in ['sales', 'profit', 'quantity', 'discount']:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors='coerce')
        else:
            df = load_dataset_as_df(dataset)
            # Apply generic filters
            mappings = get_dataset_mapping(dataset)
            region_col = mappings.get('region_col')
            category_col = mappings.get('category_col')
            for col in dataset.categorical_columns or []:
                val = request.query_params.get(col)
                if not val:
                    if col == region_col:
                        val = request.query_params.get('region')
                    elif col == category_col:
                        val = request.query_params.get('category')
                if val and val != 'all' and col in df.columns:
                    df = df[df[col].astype(str).str.strip() == val]
                    
        insights = generate_automatic_insights(df, dataset)
        return Response({'insights': insights})


class ExportReportAPI(APIView):
    """
    REST API that generates a downloadable professional PDF report summarizing the current
    state of the dataset, respecting any active filters.
    """
    def get(self, request):
        dataset_id = request.query_params.get('dataset_id')
        if not dataset_id:
            return Response({'error': 'dataset_id query parameter is required.'}, status=status.HTTP_400_BAD_REQUEST)
            
        try:
            dataset = UploadedDataset.objects.get(id=dataset_id)
        except UploadedDataset.DoesNotExist:
            return Response({'error': 'Dataset not found.'}, status=status.HTTP_404_NOT_FOUND)
            
        use_sales_db = SalesRecord.objects.filter(dataset=dataset).exists()
        mappings = get_dataset_mapping(dataset)
        sales_col = mappings.get('sales_col')
        profit_col = mappings.get('profit_col')
        region_col = mappings.get('region_col')
        category_col = mappings.get('category_col')
        
        # 1. Load data & apply filters
        import pandas as pd
        if use_sales_db:
            queryset = SalesRecord.objects.filter(dataset=dataset)
            region = request.query_params.get('region')
            if region and region != 'all':
                queryset = queryset.filter(region=region)
            category = request.query_params.get('category')
            if category and category != 'all':
                queryset = queryset.filter(category=category)
            search = request.query_params.get('search')
            if search:
                queryset = queryset.filter(product_name__icontains=search) | queryset.filter(order_id__icontains=search)
                
            values_list = list(queryset.values('sales', 'profit', 'quantity', 'discount', 'region', 'category', 'customer_segment', 'order_date', 'order_id'))
            df = pd.DataFrame(values_list)
            for col in ['sales', 'profit', 'quantity', 'discount']:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors='coerce')
            if 'order_date' in df.columns:
                df['order_date'] = pd.to_datetime(df['order_date'], errors='coerce')
                    
            numerical_cols = ['sales', 'profit', 'quantity', 'discount']
            categorical_cols = ['region', 'category', 'customer_segment']
            date_cols = ['order_date']
        else:
            df = load_dataset_as_df(dataset)
            
            # Apply dynamic categorical filters
            for col in dataset.categorical_columns or []:
                val = request.query_params.get(col)
                if not val:
                    if col == region_col:
                        val = request.query_params.get('region')
                    elif col == category_col:
                        val = request.query_params.get('category')
                if val and val != 'all' and col in df.columns:
                    df = df[df[col].astype(str).str.strip() == val]
            
            # Apply search filter
            search = request.query_params.get('search')
            if search:
                search_col = None
                if dataset.headers:
                    for h in dataset.headers:
                        if any(kw in h.lower() for kw in ['product', 'item', 'name', 'category', 'description']):
                            search_col = h
                            break
                if search_col and search_col in df.columns:
                    df = df[df[search_col].astype(str).str.contains(search, case=False, na=False)]
            
            id_cols = dataset.identifier_columns or []
            numerical_cols = [c for c in dataset.numerical_columns or [] if c not in id_cols]
            numerical_cols = [c for c in numerical_cols if not any(k in c.lower() for k in ['id', 'key', 'code', 'serial', 'number', 'no.', 'no_'])]
            categorical_cols = [c for c in dataset.categorical_columns or [] if c not in id_cols]
            date_cols = dataset.date_columns or []

        # 2. Compute metrics
        kpis_list = generate_dynamic_kpis(df, dataset)
        numerical_stats = calculate_numerical_stats(df, numerical_cols)
        correlation_matrix = calculate_correlations(df, numerical_cols)
        insights = generate_automatic_insights(df, dataset)
        categorical_stats = calculate_categorical_stats(df, categorical_cols)
        time_series_data = calculate_time_series_data(df, date_cols, sales_col if not use_sales_db else 'sales', profit_col if not use_sales_db else 'profit')

        # Get currency symbol & code
        currency_code = request.query_params.get('currency', 'INR')
        if currency_code not in ['INR', 'USD', 'EUR', 'GBP']:
            currency_code = 'INR'
        CURRENCY_SYMBOLS = {
            'INR': 'Rs. ',
            'USD': '$',
            'EUR': 'EUR ',
            'GBP': 'GBP '
        }
        currency_symbol = CURRENCY_SYMBOLS[currency_code]
        
        # Check if currency is applicable
        currency_applicable = is_currency_applicable(dataset)

        # 3. Create PDF response using ReportLab
        try:
            buffer = BytesIO()
            doc = SimpleDocTemplate(
                buffer,
                pagesize=letter,
                rightMargin=54,
                leftMargin=54,
                topMargin=54,
                bottomMargin=54
            )
            
            # Setup styles
            styles = getSampleStyleSheet()
            
            title_style = ParagraphStyle(
                'ReportTitle',
                parent=styles['Heading1'],
                fontName='Helvetica-Bold',
                fontSize=24,
                leading=28,
                textColor=colors.HexColor('#0f172a'),
                alignment=1, # Center
                spaceAfter=20
            )
            
            h1_style = ParagraphStyle(
                'SectionHeader',
                parent=styles['Heading2'],
                fontName='Helvetica-Bold',
                fontSize=14,
                leading=18,
                textColor=colors.HexColor('#1e3a8a'),
                spaceBefore=15,
                spaceAfter=8,
                keepWithNext=True
            )
            
            body_style = ParagraphStyle(
                'ReportBody',
                parent=styles['Normal'],
                fontName='Helvetica',
                fontSize=10,
                leading=14,
                textColor=colors.HexColor('#334155'),
                spaceAfter=6
            )
            
            bold_body_style = ParagraphStyle(
                'ReportBodyBold',
                parent=body_style,
                fontName='Helvetica-Bold'
            )
            
            table_header_style = ParagraphStyle(
                'TableHeader',
                parent=styles['Normal'],
                fontName='Helvetica-Bold',
                fontSize=9,
                leading=11,
                textColor=colors.white
            )
            
            table_cell_style = ParagraphStyle(
                'TableCell',
                parent=styles['Normal'],
                fontName='Helvetica',
                fontSize=9,
                leading=11,
                textColor=colors.HexColor('#1e293b')
            )

            story = []
            
            # Title
            story.append(Paragraph("Analytics Report", title_style))
            story.append(Spacer(1, 10))
            
            # 1. Dataset Information Section
            story.append(Paragraph("Dataset Information", h1_style))
            info_data = [
                [Paragraph("Filename:", bold_body_style), Paragraph(dataset.filename, body_style)],
                [Paragraph("Uploaded Timestamp:", bold_body_style), Paragraph(dataset.uploaded_at.strftime('%Y-%m-%d %H:%M:%S'), body_style)],
                [Paragraph("Total Records Mapped:", bold_body_style), Paragraph(str(len(df)), body_style)]
            ]
            info_table = Table(info_data, colWidths=[150, 350])
            info_table.setStyle(TableStyle([
                ('ALIGN', (0,0), (-1,-1), 'LEFT'),
                ('VALIGN', (0,0), (-1,-1), 'TOP'),
                ('BOTTOMPADDING', (0,0), (-1,-1), 4),
            ]))
            story.append(info_table)
            story.append(Spacer(1, 15))
            
            # Helper to format numbers (financial / numeric / decimal)
            def format_num(val, col_name=None):
                if val is None:
                    return "-"
                if col_name:
                    col_lower = str(col_name).lower()
                    is_mon = any(kw in col_lower for kw in ['sales', 'profit', 'amount', 'revenue', 'price', 'cost'])
                    if currency_applicable and is_mon:
                        return f"{currency_symbol}{val:,.2f}"
                return f"{val:,.2f}" if isinstance(val, float) else f"{val:,}"

            # 2. KPI Summary Section
            if kpis_list:
                story.append(Paragraph("KPI Summary", h1_style))
                kpi_data = [[Paragraph("Metric", table_header_style), Paragraph("Value", table_header_style)]]
                for kpi in kpis_list:
                    val = kpi['value']
                    # Check format
                    if kpi['format'] == 'currency' and currency_applicable:
                        val_str = f"{currency_symbol}{val:,.2f}"
                    elif kpi['format'] == 'percentage':
                        val_str = f"{val:,.2f}%" if isinstance(val, float) else f"{val}%"
                    else:
                        val_str = format_num(val)
                    kpi_data.append([Paragraph(kpi['label'], table_cell_style), Paragraph(val_str, table_cell_style)])
                    
                kpi_table = Table(kpi_data, colWidths=[250, 250])
                kpi_table.setStyle(TableStyle([
                    ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#1e3a8a')),
                    ('TEXTCOLOR', (0,0), (-1,0), colors.whitesmoke),
                    ('ALIGN', (0,0), (-1,-1), 'LEFT'),
                    ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
                    ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#cbd5e1')),
                    ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor('#f8fafc')]),
                    ('TOPPADDING', (0,0), (-1,-1), 6),
                    ('BOTTOMPADDING', (0,0), (-1,-1), 6),
                ]))
                story.append(kpi_table)
                story.append(Spacer(1, 15))

            # 3. Numerical Statistics Section
            if numerical_stats:
                story.append(Paragraph("Numerical Statistics", h1_style))
                stats_headers = ["Numerical Variable", "Valid N", "Mean", "Median", "Min", "Max", "Std Dev"]
                stats_data = [[Paragraph(h, table_header_style) for h in stats_headers]]
                for col, m in numerical_stats.items():
                    stats_data.append([
                        Paragraph(col, table_cell_style),
                        Paragraph(str(m['count']), table_cell_style),
                        Paragraph(format_num(m['mean'], col), table_cell_style),
                        Paragraph(format_num(m['median'], col), table_cell_style),
                        Paragraph(format_num(m['min'], col), table_cell_style),
                        Paragraph(format_num(m['max'], col), table_cell_style),
                        Paragraph(format_num(m['std'], col), table_cell_style)
                    ])
                stats_table = Table(stats_data, colWidths=[120, 50, 70, 70, 60, 60, 70])
                stats_table.setStyle(TableStyle([
                    ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#1e3a8a')),
                    ('ALIGN', (0,0), (0,-1), 'LEFT'),
                    ('ALIGN', (1,0), (-1,-1), 'RIGHT'),
                    ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
                    ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#cbd5e1')),
                    ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor('#f8fafc')]),
                    ('TOPPADDING', (0,0), (-1,-1), 6),
                    ('BOTTOMPADDING', (0,0), (-1,-1), 6),
                ]))
                story.append(stats_table)
                story.append(Spacer(1, 15))

            # 4. Correlation Analysis Section
            if correlation_matrix:
                story.append(Paragraph("Correlation Analysis", h1_style))
                cols = list(correlation_matrix.keys())
                corr_headers = ["Variable"] + cols
                corr_data = [[Paragraph(h, table_header_style) for h in corr_headers]]
                for row_col in cols:
                    row_cells = [Paragraph(row_col, table_cell_style)]
                    for col in cols:
                        val = correlation_matrix[row_col].get(col, 1.0)
                        val_str = f"{val:.2f}"
                        row_cells.append(Paragraph(val_str, table_cell_style))
                    corr_data.append(row_cells)
                    
                col_width = 500 / (len(cols) + 1)
                widths = [col_width] * (len(cols) + 1)
                
                corr_table = Table(corr_data, colWidths=widths)
                corr_table.setStyle(TableStyle([
                    ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#1e3a8a')),
                    ('ALIGN', (0,0), (0,-1), 'LEFT'),
                    ('ALIGN', (1,0), (-1,-1), 'RIGHT'),
                    ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
                    ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#cbd5e1')),
                    ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor('#f8fafc')]),
                    ('TOPPADDING', (0,0), (-1,-1), 6),
                    ('BOTTOMPADDING', (0,0), (-1,-1), 6),
                ]))
                story.append(corr_table)
                story.append(Spacer(1, 15))

            # 5. Automatic Insights Section
            valid_insights = [ins for ins in insights if ins.get('message') and not ins.get('message').startswith("No ")]
            if valid_insights:
                story.append(Paragraph("Automatic Insights", h1_style))
                for ins in valid_insights:
                    msg = ins['message']
                    title = ins['title']
                    story.append(Paragraph(f"&bull; <b>{title}</b>: {msg}", body_style))
                story.append(Spacer(1, 15))

            # 6. Categorical summaries Section
            if categorical_stats:
                story.append(Paragraph("Categorical Analysis", h1_style))
                cat_headers = ["Categorical Variable", "Unique Count", "Top Category", "Frequency"]
                cat_data = [[Paragraph(h, table_header_style) for h in cat_headers]]
                for col, m in categorical_stats.items():
                    cat_data.append([
                        Paragraph(col, table_cell_style),
                        Paragraph(str(m['unique_count']), table_cell_style),
                        Paragraph(str(m['top_category']), table_cell_style),
                        Paragraph(str(m['top_frequency']), table_cell_style)
                    ])
                cat_table = Table(cat_data, colWidths=[150, 100, 150, 100])
                cat_table.setStyle(TableStyle([
                    ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#1e3a8a')),
                    ('ALIGN', (0,0), (0,-1), 'LEFT'),
                    ('ALIGN', (1,0), (1,-1), 'RIGHT'),
                    ('ALIGN', (2,0), (2,-1), 'LEFT'),
                    ('ALIGN', (3,0), (3,-1), 'RIGHT'),
                    ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
                    ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#cbd5e1')),
                    ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor('#f8fafc')]),
                    ('TOPPADDING', (0,0), (-1,-1), 6),
                    ('BOTTOMPADDING', (0,0), (-1,-1), 6),
                ]))
                story.append(cat_table)
                story.append(Spacer(1, 15))

            # 7. Available time-series summary Section
            has_valid_time_series = False
            if time_series_data:
                for col, sdata in time_series_data.items():
                    if sdata:
                        has_valid_time_series = True
                        break
                        
            if has_valid_time_series:
                story.append(Paragraph("Time-Series Analysis Summary", h1_style))
                for col, series in time_series_data.items():
                    if not series:
                        continue
                    story.append(Paragraph(f"Trend Analysis by <b>{col}</b>", body_style))
                    
                    ts_headers = ["Month", "Record Count"]
                    has_sales = 'sales' in series[0]
                    has_profit = 'profit' in series[0]
                    if has_sales:
                        ts_headers.append(sales_col or "Sales")
                    if has_profit:
                        ts_headers.append(profit_col or "Profit")
                        
                    ts_data = [[Paragraph(h, table_header_style) for h in ts_headers]]
                    for item in series:
                        row_cells = [
                            Paragraph(item['month'], table_cell_style),
                            Paragraph(str(item['count']), table_cell_style)
                        ]
                        if has_sales:
                            row_cells.append(Paragraph(format_num(item['sales'], sales_col or "Sales"), table_cell_style))
                        if has_profit:
                            row_cells.append(Paragraph(format_num(item['profit'], profit_col or "Profit"), table_cell_style))
                        ts_data.append(row_cells)
                        
                    ts_widths = [150, 100]
                    if has_sales:
                        ts_widths.append(125)
                    if has_profit:
                        ts_widths.append(125)
                        
                    ts_table = Table(ts_data, colWidths=ts_widths)
                    ts_table.setStyle(TableStyle([
                        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#1e3a8a')),
                        ('ALIGN', (0,0), (0,-1), 'LEFT'),
                        ('ALIGN', (1,0), (-1,-1), 'RIGHT'),
                        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
                        ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#cbd5e1')),
                        ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor('#f8fafc')]),
                        ('TOPPADDING', (0,0), (-1,-1), 6),
                        ('BOTTOMPADDING', (0,0), (-1,-1), 6),
                    ]))
                    story.append(ts_table)
                    story.append(Spacer(1, 15))
            
            doc.build(story)
            pdf_data = buffer.getvalue()
            buffer.close()
            
            response = HttpResponse(content_type='application/pdf')
            safe_filename = "".join([c for c in dataset.filename if c.isalnum() or c in ['.', '_', '-']])
            response['Content-Disposition'] = f'attachment; filename="analytics_report_{safe_filename}.pdf"'
            response.write(pdf_data)
            return response
            
        except Exception as e:
            import traceback
            print(traceback.format_exc())
            return Response({'error': 'An internal error occurred during report generation. Please verify your filters and try again.'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

