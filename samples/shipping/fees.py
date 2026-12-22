def shipping_fee(total, premium):
    if premium or total >= 50:
        return 0
    return 5
