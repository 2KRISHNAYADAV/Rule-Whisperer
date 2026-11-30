import csv
import io
import random

from app.core.domain import EMPLOYMENT_TYPES, FallbackAction
from app.schemas.rule import RuleSchema
from app.schemas.simulation import (
    ApplicantDecisionResult,
    ApplicantRecord,
    SimulationResponse,
    SimulationSummary,
)
from app.services.rule_engine import evaluate_applicant


def calculate_foir(monthly_income: float, monthly_emi: float, monthly_obligations: float) -> float:
    """Calculate Fixed Obligation to Income Ratio (%) safely, preventing division by zero."""
    if monthly_income <= 0:
        raise ValueError("monthly_income must be greater than zero to calculate FOIR")
    if monthly_emi < 0 or monthly_obligations < 0:
        raise ValueError("monthly_emi and monthly_obligations must be non-negative")
    return round(((monthly_emi + monthly_obligations) / monthly_income) * 100.0, 2)


def calculate_ltv(requested_loan_amount: float, collateral_value: float) -> float:
    """Calculate Loan-to-Value Ratio (%) safely, preventing division by zero."""
    if collateral_value <= 0:
        raise ValueError("collateral_value must be greater than zero to calculate LTV")
    if requested_loan_amount < 0:
        raise ValueError("requested_loan_amount must be non-negative")
    return round((requested_loan_amount / collateral_value) * 100.0, 2)


def generate_synthetic_applicants(count: int = 1000, seed: int = 42) -> list[ApplicantRecord]:
    """Generate a reproducible dataset of explicitly synthetic loan applicants."""
    rng = random.Random(seed)
    applicants: list[ApplicantRecord] = []

    emp_weights = [0.58, 0.20, 0.14, 0.08]  # salaried, self_employed, business, freelancer

    for i in range(1, count + 1):
        emp_type = rng.choices(EMPLOYMENT_TYPES, weights=emp_weights, k=1)[0]

        # Income distribution (INR/month)
        tier = rng.random()
        if tier < 0.18:
            monthly_income = float(rng.randint(12000, 24000))
        elif tier < 0.72:
            monthly_income = float(rng.randint(25000, 85000))
        else:
            monthly_income = float(rng.randint(85000, 250000))

        # CIBIL score (300-900, realistic bell-ish mix)
        cibil_raw = int(rng.gauss(720, 75))
        cibil_score = max(350, min(890, cibil_raw))

        # Obligations & EMI
        obligation_ratio = rng.uniform(0.0, 0.32)
        emi_ratio = rng.uniform(0.08, 0.42)
        monthly_obligations = round(monthly_income * obligation_ratio, 2)
        monthly_emi = round(monthly_income * emi_ratio, 2)

        foir = calculate_foir(monthly_income, monthly_emi, monthly_obligations)

        requested_loan_amount = round(monthly_income * rng.uniform(6.0, 28.0), -3)
        employment_months = rng.randint(1, 180)

        applicants.append(
            ApplicantRecord(
                applicant_id=f"APP-{i:04d}",
                employment_type=emp_type,
                monthly_income=monthly_income,
                cibil_score=cibil_score,
                monthly_emi=monthly_emi,
                monthly_obligations=monthly_obligations,
                foir=foir,
                requested_loan_amount=max(25000.0, requested_loan_amount),
                employment_months=employment_months,
                is_synthetic=True,
            )
        )

    return applicants


def run_simulation(
    rules: list[RuleSchema],
    count: int = 1000,
    seed: int = 42,
    policy_id: str = "",
    version_number: int | None = None,
    fallback_action: FallbackAction | str = FallbackAction.NO_MATCH,
    applicants: list[ApplicantRecord] | None = None,
) -> SimulationResponse:
    """Run deterministic rule evaluation across `count` synthetic applicants."""
    dataset = applicants if applicants is not None else generate_synthetic_applicants(count=count, seed=seed)
    results: list[ApplicantDecisionResult] = []

    counts = {
        "APPROVE": 0,
        "REJECT": 0,
        "REFER": 0,
        "MANUAL_REVIEW": 0,
    }
    no_match_count = 0
    conflict_count = 0

    for applicant in dataset:
        res = evaluate_applicant(rules, applicant, fallback_action=fallback_action)
        results.append(res)
        if res.is_unmatched:
            no_match_count += 1
        if res.final_outcome in counts:
            counts[res.final_outcome] += 1
        if res.conflict_detected:
            conflict_count += 1

    summary = SimulationSummary(
        total_applicants=len(dataset),
        approved_count=counts["APPROVE"],
        rejected_count=counts["REJECT"],
        referred_count=counts["REFER"],
        manual_review_count=counts["MANUAL_REVIEW"],
        no_match_count=no_match_count,
        conflict_count=conflict_count,
        seed=seed,
        is_synthetic=True,
    )

    return SimulationResponse(
        policy_id=policy_id,
        version_number=version_number,
        summary=summary,
        results=results,
    )


def export_simulation_csv(simulation: SimulationResponse) -> str:
    """Serialize simulation results to CSV with explicit synthetic data markers."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "is_synthetic",
            "applicant_id",
            "employment_type",
            "monthly_income",
            "cibil_score",
            "monthly_emi",
            "monthly_obligations",
            "foir",
            "requested_loan_amount",
            "employment_months",
            "final_outcome",
            "winning_rule_id",
            "matched_rule_ids",
            "conflict_detected",
            "manual_review_required",
            "reason",
        ]
    )

    for r in simulation.results:
        a = r.applicant
        writer.writerow(
            [
                a.is_synthetic,
                a.applicant_id,
                a.employment_type,
                a.monthly_income,
                a.cibil_score,
                a.monthly_emi,
                a.monthly_obligations,
                a.foir,
                a.requested_loan_amount,
                a.employment_months,
                r.final_outcome,
                r.winning_rule_id or "",
                ";".join(r.matched_rule_ids),
                r.conflict_detected,
                r.manual_review_required,
                r.reason,
            ]
        )

    return buffer.getvalue()
