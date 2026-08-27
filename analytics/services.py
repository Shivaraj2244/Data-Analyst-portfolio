import pandas as pd
import numpy as np
from data_management.models import DatasetRecord
from data_management.services import get_dataset_mapping

def load_dataset_as_df(dataset):
    """
    Retrieves the generic DatasetRecord entries from MySQL and builds a Pandas DataFrame,
    coercing data types based on the classified numerical, date, and categorical schemas.
    """
    records = DatasetRecord.objects.filter(dataset=dataset).order_by('row_index')
    data_list = [r.data for r in records]
    
    if not data_list:
        return pd.DataFrame()
        
    df = pd.DataFrame(data_list)
    
    # Coerce numerical columns, excluding identifiers
    id_cols = dataset.identifier_columns or []
    numerical_columns = [c for c in dataset.numerical_columns or [] if c not in id_cols]
    for col in numerical_columns:
        if col in df.columns:
            # Strip potential currency signs/commas again for safety
            df[col] = df[col].astype(str).str.replace('$', '', regex=False)
            df[col] = df[col].str.replace(',', '', regex=False)
            df[col] = df[col].str.replace('%', '', regex=False)
            df[col] = df[col].str.strip()
            df[col] = pd.to_numeric(df[col], errors='coerce')
            
    # Coerce date columns
    date_columns = dataset.date_columns or []
    for col in date_columns:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors='coerce')
            
    # Ensure identifier columns are treated as strings
    for col in id_cols:
        if col in df.columns:
            df[col] = df[col].astype(str).str.strip()
            
    return df

def calculate_numerical_stats(df, numerical_cols):
    """
    Calculates appropriate statistics (count, mean, median, min, max, std) for numeric columns.
    """
    stats = {}
    if df.empty:
        return stats
        
    for col in numerical_cols:
        if col in df.columns:
            series = df[col].dropna()
            count = int(series.count())
            if count > 0:
                stats[col] = {
                    'count': count,
                    'mean': float(series.mean()),
                    'median': float(series.median()),
                    'min': float(series.min()),
                    'max': float(series.max()),
                    'std': float(series.std()) if count > 1 else 0.0
                }
            else:
                stats[col] = {
                    'count': 0,
                    'mean': 0.0,
                    'median': 0.0,
                    'min': 0.0,
                    'max': 0.0,
                    'std': 0.0
                }
    return stats

def calculate_categorical_stats(df, categorical_cols):
    """
    Generates categorical summaries including unique counts, top category, its frequency,
    and a top-10 frequency distribution list.
    """
    stats = {}
    if df.empty:
        return stats
        
    for col in categorical_cols:
        if col in df.columns:
            series = df[col].dropna().astype(str).str.strip()
            unique_count = int(series.nunique())
            
            if unique_count > 0:
                val_counts = series.value_counts()
                top_category = str(val_counts.index[0])
                top_frequency = int(val_counts.iloc[0])
                
                # Fetch top 10 categories for distribution
                distribution = {str(k): int(v) for k, v in val_counts.head(10).to_dict().items()}
                
                stats[col] = {
                    'unique_count': unique_count,
                    'top_category': top_category,
                    'top_frequency': top_frequency,
                    'frequency_distribution': distribution
                }
            else:
                stats[col] = {
                    'unique_count': 0,
                    'top_category': 'None',
                    'top_frequency': 0,
                    'frequency_distribution': {}
                }
    return stats

def calculate_correlations(df, numerical_cols):
    """
    Computes Pearson correlation coefficients between numerical columns.
    """
    if df.empty or len(numerical_cols) < 2:
        return {}
        
    valid_cols = [col for col in numerical_cols if col in df.columns]
    if len(valid_cols) < 2:
        return {}
        
    # Drop rows where all elements are null in these columns
    sub_df = df[valid_cols].dropna(how='all')
    if sub_df.empty:
        return {}
        
    # Compute correlation matrix, fill NaNs with 0
    corr_df = sub_df.corr().fillna(0.0)
    
    corr_matrix = {}
    for col in corr_df.columns:
        corr_matrix[col] = {str(k): float(v) for k, v in corr_df[col].to_dict().items()}
        
    return corr_matrix

def calculate_time_series_data(df, date_cols, sales_col=None, profit_col=None):
    """
    Detects possible date columns and generates monthly time-based summaries.
    Aggregates record count, and sales/profit totals if available.
    """
    time_series = {}
    if df.empty or not date_cols:
        return time_series
        
    for col in date_cols:
        if col in df.columns:
            temp_df = df[[col]].copy()
            temp_df = temp_df.dropna(subset=[col])
            
            if temp_df.empty:
                continue
                
            # Add sales and profit if available
            if sales_col and sales_col in df.columns:
                temp_df['sales'] = pd.to_numeric(df[sales_col], errors='coerce').fillna(0.0)
            if profit_col and profit_col in df.columns:
                temp_df['profit'] = pd.to_numeric(df[profit_col], errors='coerce').fillna(0.0)
                
            temp_df['count'] = 1
            
            # Format period index to string
            temp_df['month'] = temp_df[col].dt.to_period('M').astype(str)
            
            agg_dict = {'count': 'sum'}
            if 'sales' in temp_df.columns:
                agg_dict['sales'] = 'sum'
            if 'profit' in temp_df.columns:
                agg_dict['profit'] = 'sum'
                
            grouped = temp_df.groupby('month').agg(agg_dict).reset_index()
            grouped = grouped.sort_values('month')
            
            monthly_data = []
            for _, row in grouped.iterrows():
                entry = {
                    'month': str(row['month']),
                    'count': int(row['count'])
                }
                if 'sales' in row:
                    entry['sales'] = float(row['sales'])
                if 'profit' in row:
                    entry['profit'] = float(row['profit'])
                monthly_data.append(entry)
                
            time_series[col] = monthly_data
            
    return time_series

def generate_dynamic_kpis(df, dataset):
    """
    Heuristic rule engine to construct up to 4 dynamic KPIs based on columns.
    First KPI is always "Total Records" (filtered count). Remaining up to 3 cards
    are "Average <COLUMN>" for numerical columns.
    """
    kpis = []
    if df.empty:
        return kpis
        
    # 1. Total Records (Always first)
    kpis.append({
        'label': 'Total Records',
        'value': len(df),
        'format': 'integer',
        'icon': 'fa-solid fa-hashtag',
        'icon_class': 'orders'
    })
    
    # 2. Extract remaining numeric columns that are not identifiers
    id_cols = dataset.identifier_columns or []
    remaining_numerical = []
    for c in dataset.numerical_columns or []:
        if c in id_cols:
            continue
        c_lower = c.lower()
        if any(k in c_lower for k in ['id', 'key', 'code', 'serial', 'number', 'no.', 'no_']):
            continue
        remaining_numerical.append(c)
        
    for col in remaining_numerical:
        if len(kpis) >= 4:
            break
            
        # Find case-insensitive match in df.columns
        match_col = None
        for df_c in df.columns:
            if str(df_c).lower() == str(col).lower():
                match_col = df_c
                break
                
        if match_col is not None:
            mean_val = df[match_col].mean()
            if not pd.isna(mean_val):
                # Check if it's a monetary column
                col_lower = col.lower()
                is_monetary = any(kw in col_lower for kw in ['sales', 'profit', 'amount', 'revenue', 'price', 'cost'])
                kpis.append({
                    'label': f'Average {col}',
                    'value': float(mean_val),
                    'format': 'currency' if is_monetary else 'decimal',
                    'icon': 'fa-solid fa-calculator',
                    'icon_class': 'margin'
                })
                
    return kpis

def generate_automatic_insights(df, dataset):
    """
    Generates a list of simple, reusable insights from the dataset.
    """
    insights = []
    
    # 1. GENERATE DATASET INSIGHTS
    total_records = len(df) if not df.empty else 0
    id_cols = list(dataset.identifier_columns or [])

    # Columns already classified as numerical or date by the main cleaning pipeline
    # take precedence and must never be re-labeled as identifiers here, even if they
    # happen to have a high-uniqueness ratio (e.g. exam scores, prices, measurements).
    already_classified = set(dataset.numerical_columns or []) | set(dataset.date_columns or [])

    # Dynamically classify any remaining identifier columns using the existing schema
    # detection logic, but only for columns that haven't already been classified.
    id_keywords = ['id', 'key', 'code', 'serial', 'number', 'no.', 'no_']
    for col in df.columns:
        if col in already_classified:
            continue
        if col not in id_cols:
            if any(k in col.lower() for k in id_keywords):
                id_cols.append(col)
                continue
            if len(df) >= 10:
                non_null = df[col].dropna()
                if not non_null.empty:
                    unique_ratio = non_null.nunique() / len(non_null)
                    if unique_ratio > 0.95:
                        id_cols.append(col)
                        
    # Exclude ID columns from numerical and categorical lists for classification accuracy
    num_cols = [c for c in dataset.numerical_columns or [] if c not in id_cols]
    cat_cols = [c for c in dataset.categorical_columns or [] if c not in id_cols]
    date_cols = dataset.date_columns or []
    
    # Missing-value summary
    missing_summary_list = []
    if dataset.missing_before:
        for col, count in dataset.missing_before.items():
            if count > 0:
                missing_summary_list.append(f"{col}: {count}")
                
    if missing_summary_list:
        missing_msg = "Missing values detected and handled: " + ", ".join(missing_summary_list)
    else:
        missing_msg = "No missing values detected."
        
    insights.append({
        "type": "dataset",
        "title": "Dataset Summary",
        "message": f"The dataset has {total_records} records, {len(num_cols)} numerical columns, {len(cat_cols)} categorical columns, {len(date_cols)} date columns, and {len(id_cols)} identifier columns. {missing_msg}",
        "value": total_records
    })
    
    # 2. NUMERICAL INSIGHTS
    if num_cols and not df.empty:
        means = {}
        maxs = {}
        mins = {}
        stds = {}
        
        for col in num_cols:
            if col in df.columns:
                series = pd.to_numeric(df[col], errors='coerce').dropna()
                if not series.empty:
                    means[col] = float(series.mean())
                    maxs[col] = float(series.max())
                    mins[col] = float(series.min())
                    if len(series) > 1:
                        stds[col] = float(series.std())
                    else:
                        stds[col] = 0.0
                        
        if means:
            highest_mean_col = max(means, key=means.get)
            insights.append({
                "type": "numerical",
                "title": "Highest Average",
                "message": f"{highest_mean_col} has the highest average among the numerical columns.",
                "value": round(means[highest_mean_col], 2)
            })
            lowest_mean_col = min(means, key=means.get)
            insights.append({
                "type": "numerical",
                "title": "Lowest Average",
                "message": f"{lowest_mean_col} has the lowest average among the numerical columns.",
                "value": round(means[lowest_mean_col], 2)
            })
        if maxs:
            highest_max_col = max(maxs, key=maxs.get)
            insights.append({
                "type": "numerical",
                "title": "Highest Maximum",
                "message": f"{highest_max_col} has the highest maximum value.",
                "value": round(maxs[highest_max_col], 2)
            })
        if mins:
            lowest_min_col = min(mins, key=mins.get)
            insights.append({
                "type": "numerical",
                "title": "Lowest Minimum",
                "message": f"{lowest_min_col} has the lowest minimum value.",
                "value": round(mins[lowest_min_col], 2)
            })
        if stds:
            highest_std_col = max(stds, key=stds.get)
            insights.append({
                "type": "numerical",
                "title": "Highest Standard Deviation",
                "message": f"{highest_std_col} has the highest standard deviation among the numerical columns.",
                "value": round(stds[highest_std_col], 2)
            })

    # 3. CATEGORICAL INSIGHTS
    if cat_cols and not df.empty:
        for col in cat_cols:
            if col in df.columns:
                series = df[col].astype(str).str.strip().dropna()
                # Exclude any fallback 'Unknown' or empty values to get real categories
                series = series[series != '']
                if not series.empty:
                    unique_count = int(series.nunique())
                    val_counts = series.value_counts()
                    if not val_counts.empty:
                        top_cat = val_counts.index[0]
                        insights.append({
                            "type": "categorical",
                            "title": f"{col} Frequency",
                            "message": f"{col} has {unique_count} unique categories. {top_cat} is the most frequent category.",
                            "value": unique_count
                        })

    # 4. CORRELATION INSIGHTS
    if len(num_cols) < 2 or df.empty:
        insights.append({
            "type": "correlation",
            "title": "Correlation Analysis",
            "message": "No correlation insights available.",
            "value": None
        })
    else:
        valid_cols = [c for c in num_cols if c in df.columns]
        if len(valid_cols) < 2:
            insights.append({
                "type": "correlation",
                "title": "Correlation Analysis",
                "message": "No correlation insights available.",
                "value": None
            })
        else:
            sub_df = df[valid_cols].dropna(how='all')
            if sub_df.empty or len(sub_df.columns) < 2:
                insights.append({
                    "type": "correlation",
                    "title": "Correlation Analysis",
                    "message": "No correlation insights available.",
                    "value": None
                })
            else:
                corr_df = sub_df.corr().fillna(0.0)
                
                pos_corr = []
                neg_corr = []
                
                for i in range(len(valid_cols)):
                    for j in range(i + 1, len(valid_cols)):
                        c1 = valid_cols[i]
                        c2 = valid_cols[j]
                        val = float(corr_df.loc[c1, c2])
                        if val >= 0:
                            pos_corr.append((val, c1, c2))
                        else:
                            neg_corr.append((val, c1, c2))
                            
                if pos_corr:
                    max_pos = max(pos_corr, key=lambda x: x[0])
                    insights.append({
                        "type": "correlation",
                        "title": "Strongest Positive Correlation",
                        "message": f"Strongest positive correlation is between {max_pos[1]} and {max_pos[2]} ({round(max_pos[0], 2)}).",
                        "value": round(max_pos[0], 2)
                    })
                if neg_corr:
                    min_neg = min(neg_corr, key=lambda x: x[0])
                    insights.append({
                        "type": "correlation",
                        "title": "Strongest Negative Correlation",
                        "message": f"Strongest negative correlation is between {min_neg[1]} and {min_neg[2]} ({round(min_neg[0], 2)}).",
                        "value": round(min_neg[0], 2)
                    })
                
                if not pos_corr and not neg_corr:
                    insights.append({
                        "type": "correlation",
                        "title": "Correlation Analysis",
                        "message": "No correlation insights available.",
                        "value": None
                    })

    # 5. DATE INSIGHTS
    if not date_cols or df.empty:
        insights.append({
            "type": "date",
            "title": "Date Analysis",
            "message": "No date-based insights available.",
            "value": None
        })
    else:
        for col in date_cols:
            if col in df.columns:
                series = pd.to_datetime(df[col], errors='coerce').dropna()
                if not series.empty:
                    earliest = series.min()
                    latest = series.max()
                    delta_days = (latest - earliest).days
                    
                    earliest_str = earliest.strftime('%Y-%m-%d')
                    latest_str = latest.strftime('%Y-%m-%d')
                    
                    insights.append({
                        "type": "date",
                        "title": f"{col} Date Range",
                        "message": f"{col} ranges from {earliest_str} to {latest_str} (a span of {delta_days} days).",
                        "value": delta_days
                    })
                    
    return insights

