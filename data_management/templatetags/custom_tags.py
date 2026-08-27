from django import template

register = template.Library()

@register.filter(name='reglookup')
def reglookup(value, arg):
    """
    Lookup a value dynamically from a dict or object in template context.
    If value is a dict, it performs a key lookup.
    If value is a model instance (or any other object), it performs an attribute lookup,
    falling back to mapping aliases if needed.
    """
    if value is None:
        return None
    if isinstance(value, dict):
        return value.get(str(arg))

    # DatasetRecord instances (generic, non-sales datasets) store their row
    # values inside the `data` JSON field rather than as direct model
    # attributes, so look there first before falling back to attribute lookup.
    if hasattr(value, 'data') and isinstance(getattr(value, 'data'), dict):
        record_data = value.data
        if str(arg) in record_data:
            return record_data.get(str(arg))
        # Case-insensitive fallback in case header casing differs slightly
        arg_lower = str(arg).strip().lower()
        for key, val in record_data.items():
            if str(key).strip().lower() == arg_lower:
                return val

    # If it is a Django Model or general object, try attribute lookup
    # Normalize argument name to lowercase and stripped
    arg_clean = str(arg).strip().lower()
    
    # Try custom mapping mapping
    try:
        from data_management.services import COLUMN_MAP
        for field_name, aliases in COLUMN_MAP.items():
            if arg_clean == field_name or arg_clean in aliases:
                if hasattr(value, field_name):
                    return getattr(value, field_name)
    except ImportError:
        pass
        
    # Fallback to direct attribute lookup
    if hasattr(value, str(arg)):
        return getattr(value, str(arg))
    elif hasattr(value, arg_clean):
        return getattr(value, arg_clean)
        
    return None

