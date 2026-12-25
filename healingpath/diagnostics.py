"""Bounded process counters and timings only; never log inputs or exceptions."""
from collections import Counter
from functools import wraps
import logging
import time

counts=Counter()
logger=logging.getLogger('uvicorn.error.healingpath.providers')


def observe(integration):
    def decorate(function):
        @wraps(function)
        async def run(*args,**kwargs):
            start=time.monotonic();counts[integration]+=1;status='error'
            try:
                result=await function(*args,**kwargs)
                status='partial' if getattr(result,'failures',None) else 'ok'
                return result
            finally:
                logger.info('provider integration=%s status=%s elapsed_ms=%d count=%d',
                    integration,status,round((time.monotonic()-start)*1000),counts[integration])
        return run
    return decorate
