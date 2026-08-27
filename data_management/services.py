import pandas as pd
import numpy as np
import datetime
from django.db import transaction
from django.utils import timezone
from .models import UploadedDataset, DatasetRecord
from analytics.models import SalesRecord

# Aliases mapping for the dashboard Sales schema fallback
COLUMN_MAP = {
    'order_id': ['order id', 'order_id', 'orderid', 'id'],
    'order_date': ['order date', 'order_date', 'orderdate', 'date', 'transaction_date'],
    'category': ['category', 'product category', 'product_category'],
    'sub_category': ['sub-category', 'sub category', 'sub_category', 'subcategory'],
    'product_name': ['product name', 'product_name', 'productname', 'product'],
    'sales': ['sales', 'sales_amount', 'salesamount', 'amount', 'revenue'],
    'quantity': ['quantity', 'qty', 'units', 'quantity_ordered'],
    'discount': ['discount', 'discount_rate', 'promo_discount'],
    'profit': ['profit', 'net_profit', 'earnings'],
    'region': ['region', 'territory', 'zone', 'area'],
    'customer_segment': ['segment', 'customer_segment', 'customer segment', 'cust_segment']
}

def clean_and_process_csv(dataset_id):
    """
    Generic Pandas-based data cleaning and schema classification pipeline.
    It removes duplicate rows, cleans missing values, detects column types
    (numerical, categorical, date), saves catalog metadata, and stores records in MySQL.
    """
    dataset = UploadedDataset.objects.get(id=dataset_id)
    dataset.status = 'PROCESSING'
    dataset.processing_log = "Starting generic data cleaning pipeline...\n"
    dataset.save()

    try:
        # Load CSV file
        file_path = dataset.file.path
        try:
            df = pd.read_csv(file_path)
        except pd.errors.EmptyDataError:
            raise ValueError("The uploaded CSV file is empty.")
        except Exception as e:
            raise ValueError(f"Malformed or invalid CSV file structure: {str(e)}")

        if df.empty:
            raise ValueError("The uploaded CSV contains no rows of data.")

        original_row_count = df.shape[0]
        dataset.processing_log += f"Loaded file successfully. Dimensions: {original_row_count} rows, {df.shape[1]} columns.\n"

        # Step 1: Get missing values count BEFORE cleaning
        missing_before = {str(k): int(v) for k, v in df.isnull().sum().to_dict().items()}

        # Step 2: Remove completely empty columns
        df = df.dropna(how='all', axis=1)
        dataset.processing_log += f"Removed completely empty columns. Remaining columns: {df.shape[1]}.\n"

        # Step 3: Remove duplicate rows
        duplicates_removed = int(df.duplicated().sum())
        df = df.drop_duplicates()
        dataset.processing_log += f"Removed {duplicates_removed} duplicate rows.\n"

        # Step 4: Classify and clean columns dynamically
        num_cols = []
        cat_cols = []
        date_cols = []
        id_cols = []

        for col in df.columns:
            non_null_series = df[col].dropna()
            if len(non_null_series) == 0:
                cat_cols.append(col)
                df[col] = df[col].fillna("Unknown")
                continue

            # A. Detect Identifier columns by explicit ID name keywords first (ID, key, code, serial, etc.)
            is_id = False
            col_lower = col.lower()
            id_keywords = ['id', 'key', 'code', 'serial', 'number', 'no.', 'no_']
            if any(k in col_lower for k in id_keywords):
                is_id = True

            if is_id:
                id_cols.append(col)
                df[col] = df[col].astype(str).str.strip().fillna('Unknown')
                df[col] = df[col].replace('nan', 'Unknown').replace('', 'Unknown')
                continue

            # B. Detect Numerical columns second
            is_num = False
            if pd.api.types.is_numeric_dtype(df[col]):
                is_num = True
            else:
                # Clean potential currency signs and commas
                cleaned_series = non_null_series.astype(str).str.replace('$', '', regex=False)
                cleaned_series = cleaned_series.str.replace(',', '', regex=False)
                cleaned_series = cleaned_series.str.replace('%', '', regex=False)
                cleaned_series = cleaned_series.str.strip()
                try:
                    sample = cleaned_series.sample(min(100, len(cleaned_series)))
                    parsed_sample = pd.to_numeric(sample, errors='coerce')
                    if parsed_sample.notnull().sum() / len(sample) > 0.8:
                        is_num = True
                        col_clean = df[col].astype(str).str.replace('$', '', regex=False)
                        col_clean = col_clean.str.replace(',', '', regex=False)
                        col_clean = col_clean.str.replace('%', '', regex=False)
                        col_clean = col_clean.str.strip()
                        df[col] = pd.to_numeric(col_clean, errors='coerce')
                except Exception:
                    pass

            if is_num:
                num_cols.append(col)
                # Fill missing numbers with column's median
                median_val = df[col].median()
                if pd.isnull(median_val):
                    median_val = 0.0
                df[col] = df[col].fillna(median_val)
                if (df[col] % 1 == 0).all():
                    df[col] = df[col].astype(int)
                continue

            # C. Detect Date columns third
            is_date = False
            if pd.api.types.is_datetime64_any_dtype(df[col]):
                is_date = True
            else:
                try:
                    # Sample up to 100 rows to quickly verify datetime pattern
                    sample = non_null_series.sample(min(100, len(non_null_series)))
                    parsed_sample = pd.to_datetime(sample, errors='coerce', format='mixed')
                    # If more than 80% of values are successfully parsed as dates
                    if parsed_sample.notnull().sum() / len(sample) > 0.8:
                        is_date = True
                        df[col] = pd.to_datetime(df[col], errors='coerce', format='mixed')
                except Exception:
                    pass

            if is_date:
                date_cols.append(col)
                df[col] = df[col].ffill().bfill()
                if df[col].isnull().any():
                    df[col] = df[col].fillna(pd.Timestamp.now())
                continue

            # D. Detect Uniqueness-based Identifier columns (string/integer IDs with no ID keyword)
            unique_ratio = non_null_series.nunique() / len(non_null_series) if len(non_null_series) > 0 else 0
            if len(df) >= 10 and unique_ratio > 0.95:
                id_cols.append(col)
                df[col] = df[col].astype(str).str.strip().fillna('Unknown')
                df[col] = df[col].replace('nan', 'Unknown').replace('', 'Unknown')
                continue

            # E. Categorical (Fallback)
            cat_cols.append(col)
            df[col] = df[col].astype(str).str.strip().fillna('Unknown')
            df[col] = df[col].replace('nan', 'Unknown').replace('', 'Unknown')

        cleaned_row_count = df.shape[0]
        dataset.processing_log += "Finished dynamic column schema classification.\n"

        # Step 5: Get missing values count AFTER cleaning
        missing_after = {str(k): int(v) for k, v in df.isnull().sum().to_dict().items()}

        # Step 6: Generate JSON Preview (First 10 rows)
        preview_rows = []
        for idx, row in df.head(10).iterrows():
            row_dict = {}
            for col in df.columns:
                val = row[col]
                if isinstance(val, pd.Timestamp):
                    row_dict[col] = val.strftime('%Y-%m-%d')
                elif isinstance(val, (np.integer, np.int64, int)):
                    row_dict[col] = int(val)
                elif isinstance(val, (np.floating, np.float64, float)):
                    row_dict[col] = float(val)
                elif pd.isnull(val):
                    row_dict[col] = None
                else:
                    row_dict[col] = str(val)
            preview_rows.append(row_dict)

        preview_data = {
            'headers': list(df.columns),
            'rows': preview_rows
        }

        # Step 7: Bulk save generic DatasetRecord objects in a transaction
        dataset_records = []
        for idx, row in df.iterrows():
            row_dict = {}
            for col in df.columns:
                val = row[col]
                if isinstance(val, pd.Timestamp):
                    row_dict[col] = val.strftime('%Y-%m-%d %H:%M:%S')
                elif isinstance(val, (datetime.date, datetime.datetime)):
                    row_dict[col] = val.isoformat()
                elif isinstance(val, (np.integer, np.int64, int)):
                    row_dict[col] = int(val)
                elif isinstance(val, (np.floating, np.float64, float)):
                    row_dict[col] = float(val)
                elif pd.isnull(val):
                    row_dict[col] = None
                else:
                    row_dict[col] = str(val)
            
            dataset_records.append(DatasetRecord(
                dataset=dataset,
                row_index=idx,
                data=row_dict
            ))

        # Perform writes inside atomic block
        with transaction.atomic():
            DatasetRecord.objects.filter(dataset=dataset).delete()
            DatasetRecord.objects.bulk_create(dataset_records, batch_size=1000)

        # Step 8: Sales Dashboard Fallback Check (Prompt 1 compatibility)
        # We check if this CSV contains columns matching our Sales schema. If so, copy to SalesRecord table.
        df_cols_clean = [str(c).strip().lower() for c in df.columns]
        mapped_columns = {}
        missing_sales_cols = []

        for target_field, aliases in COLUMN_MAP.items():
            matched_alias = None
            for alias in aliases:
                if alias in df_cols_clean:
                    matched_alias = alias
                    break
            if matched_alias:
                # Retrieve original column case
                actual_col = [c for c in df.columns if str(c).strip().lower() == matched_alias][0]
                mapped_columns[actual_col] = target_field
            else:
                missing_sales_cols.append(target_field)

        has_sales_schema = (len(missing_sales_cols) == 0)
        if has_sales_schema:
            dataset.processing_log += "Sales schema matched. Copying records to Executive Sales database.\n"
            sales_df = df[list(mapped_columns.keys())].rename(columns=mapped_columns)
            
            # Format order_date correctly
            sales_df['order_date'] = pd.to_datetime(sales_df['order_date'], errors='coerce')
            sales_df = sales_df.dropna(subset=['order_date', 'order_id'])
            
            sales_records = []
            for idx, row in sales_df.iterrows():
                sales_records.append(SalesRecord(
                    dataset=dataset,
                    order_id=str(row['order_id']),
                    order_date=row['order_date'].date(),
                    category=str(row['category']),
                    sub_category=str(row['sub_category']),
                    product_name=str(row['product_name']),
                    sales=float(row['sales']),
                    quantity=int(row['quantity']),
                    discount=float(row['discount']),
                    profit=float(row['profit']),
                    region=str(row['region']),
                    customer_segment=str(row['customer_segment'])
                ))
            
            with transaction.atomic():
                SalesRecord.objects.filter(dataset=dataset).delete()
                SalesRecord.objects.bulk_create(sales_records, batch_size=1000)
            dataset.processing_log += "Successfully updated Executive Sales database.\n"
        else:
            dataset.processing_log += f"Skipping Executive Sales database update. Missing columns: {missing_sales_cols}.\n"

        # Update metadata properties in dataset model
        dataset.status = 'CLEANED'
        dataset.row_count = cleaned_row_count
        dataset.column_count = len(df.columns)
        dataset.original_row_count = original_row_count
        dataset.cleaned_row_count = cleaned_row_count
        dataset.duplicates_removed = duplicates_removed
        dataset.missing_before = missing_before
        dataset.missing_after = missing_after
        dataset.numerical_columns = num_cols
        dataset.categorical_columns = cat_cols
        dataset.date_columns = date_cols
        dataset.identifier_columns = id_cols
        dataset.headers = list(df.columns)
        dataset.preview_data = preview_data
        dataset.processing_log += f"Dataset cleaning completed at {timezone.now()}.\n"
        dataset.save()
        return True

    except Exception as e:
        error_msg = f"Data processing failed: {str(e)}"
        dataset.status = 'FAILED'
        dataset.error_message = error_msg
        dataset.processing_log += f"Fatal Pipeline Error: {error_msg}\n"
        dataset.save()
        return False


def get_dataset_mapping(dataset):
    """
    Analyzes the cleaned dataset headers and dynamically maps them to standard metrics
    (sales, profit, order, category, region, date, segment) using fuzzy keyword matching
    and categorical/identifier fallbacks.
    """
    headers = dataset.headers or []
    
    # Initialize mappings
    date_col = None
    sales_col = None
    profit_col = None
    order_col = None
    region_col = None
    category_col = None
    segment_col = None

    # 1. Date column mapping: use first detected date column
    if dataset.date_columns:
        date_col = dataset.date_columns[0]

    # 2. Sales/Revenue column mapping
    sales_keywords = ['sales', 'revenue', 'amount', 'price', 'spend', 'cost', 'total', 'purchase']
    for kw in sales_keywords:
        for h in headers:
            if kw in h.lower():
                sales_col = h
                break
        if sales_col:
            break

    # 3. Profit column mapping
    profit_keywords = ['profit', 'margin', 'earnings', 'gain', 'net']
    for kw in profit_keywords:
        for h in headers:
            if kw in h.lower():
                profit_col = h
                break
        if profit_col:
            break

    # 4. Order ID / Transaction ID mapping
    order_keywords = ['order', 'transaction', 'invoice', 'receipt', 'customer id', 'customer_id', 'id']
    for kw in order_keywords:
        for h in headers:
            if kw in h.lower():
                order_col = h
                break
        if order_col:
            break

    # 5. Region/Location mapping
    region_keywords = ['region', 'location', 'city', 'state', 'country', 'territory', 'zone']
    for kw in region_keywords:
        for h in headers:
            if kw in h.lower():
                region_col = h
                break
        if region_col:
            break

    # 6. Category mapping
    category_keywords = ['category', 'class', 'group', 'type', 'item']
    for kw in category_keywords:
        for h in headers:
            if kw in h.lower():
                category_col = h
                break
        if category_col:
            break

    # 7. Segment mapping
    segment_keywords = ['segment', 'customer segment', 'gender', 'size', 'season', 'payment', 'level', 'department']
    for kw in segment_keywords:
        for h in headers:
            if kw in h.lower():
                segment_col = h
                break
        if segment_col:
            break

    # 8. Fallback mapping using categorized columns
    id_cols = dataset.identifier_columns or []
    cat_cols_clean = [c for c in dataset.categorical_columns or [] if c not in id_cols]
    
    if not order_col and id_cols:
        order_col = id_cols[0]

    if not category_col and len(cat_cols_clean) > 0:
        category_col = cat_cols_clean[0]

    if not region_col and len(cat_cols_clean) > 1:
        region_col = cat_cols_clean[1]

    if not segment_col:
        if len(cat_cols_clean) > 2:
            segment_col = cat_cols_clean[2]
        elif len(cat_cols_clean) > 0 and cat_cols_clean[0] != category_col:
            segment_col = cat_cols_clean[0]
        elif len(cat_cols_clean) > 1 and cat_cols_clean[1] != region_col:
            segment_col = cat_cols_clean[1]

    return {
        'date_col': date_col,
        'sales_col': sales_col,
        'profit_col': profit_col,
        'order_col': order_col,
        'region_col': region_col,
        'category_col': category_col,
        'segment_col': segment_col
    }


def is_currency_applicable(dataset):
    """
    Heuristically determines whether the dataset contains currency values.
    Returns True if Sales schema is matched (SalesRecord exists), or if matched
    sales/profit columns have strong monetary keywords and do not have non-monetary keywords.
    """
    if not dataset:
        return False
        
    # 1. Check if SalesRecord is populated for this dataset
    from analytics.models import SalesRecord
    if SalesRecord.objects.filter(dataset=dataset).exists():
        return True
        
    # 2. Check if the matched columns in get_dataset_mapping are actually monetary
    mappings = get_dataset_mapping(dataset)
    sales_col = mappings.get('sales_col')
    profit_col = mappings.get('profit_col')
    
    strong_keywords = ['sales', 'revenue', 'price', 'spend', 'cost', 'profit', 'earnings', 'wage', 'salary', 'fee', 'tax', 'purchase_amount', 'purchase amount', 'amount']
    exclude_keywords = ['marks', 'score', 'points', 'count', 'quantity', 'percent', 'age', 'rating', 'grade', 'id', 'number', 'total_records', 'total records', 'volume', 'unit']
    
    def check_col(col_name):
        if not col_name:
            return False
        col_lower = col_name.lower()
        if any(ex in col_lower for ex in exclude_keywords):
            return False
        return any(kw in col_lower for kw in strong_keywords)
        
    if check_col(sales_col) or check_col(profit_col):
        return True
        
    return False

