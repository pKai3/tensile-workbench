"""One bounded background lane for review calculations; widgets stay on the UI loop."""
from concurrent.futures import ThreadPoolExecutor

REVIEW_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix='tensile-review')
