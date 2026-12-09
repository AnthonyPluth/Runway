# Plaid's paid Transactions Refresh add-on stays unused: transactions come in with the daily /transactions/sync.
def sync(call, item):
    # ok: runway-plaid-transactions-refresh
    return call("/transactions/sync", {"access_token": item["access_token"]})


def refresh(call, item):
    # ruleid: runway-plaid-transactions-refresh
    return call("/transactions/refresh", {"access_token": item["access_token"]})
