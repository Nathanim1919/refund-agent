class FakeProvider:
    def __init__(self) -> None:
        self.refunds = {}

    def refund(self, key, amount_cents):
        if key not in self.refunds:
            self.refunds[key] = {
                "id": f"pay_{key}",
                "amount_cents": amount_cents,
            }
        return self.refunds[key]["id"]
