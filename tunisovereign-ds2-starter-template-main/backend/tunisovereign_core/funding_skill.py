from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext


MILLI = Decimal("0.001")


class QuadraticFundingMathSkill:
    skill_name = "QuadraticFundingMathSkill"

    def execute(self, contributions_by_user):
        try:
            amounts = [
                Decimal(str(value))
                for value in contributions_by_user.values()
            ]
        except (AttributeError, InvalidOperation, TypeError, ValueError):
            raise ValueError("Fournissez un montant valide par compte.")

        if any(not amount.is_finite() or amount <= 0 for amount in amounts):
            raise ValueError("Les contributions doivent être positives.")

        with localcontext() as context:
            context.prec = 50

            try:
                if any(amount != amount.quantize(MILLI) for amount in amounts):
                    raise ValueError("Utilisez au maximum trois décimales.")

                direct = sum(amounts, Decimal("0"))

                roots = sum(
                    (amount.sqrt() for amount in amounts),
                    Decimal("0"),
                )

                matching = max(
                    roots * roots - direct,
                    Decimal("0"),
                )

                matching = matching.quantize(
                    MILLI,
                    rounding=ROUND_HALF_UP,
                )

                direct = direct.quantize(MILLI)

            except InvalidOperation:
                raise ValueError("Montant trop grand pour le calcul.")

        return {
            "contributors_count": len(amounts),
            "direct_contributions": direct,
            "theoretical_matching": matching,
        }