"""사내 직급별 표준 연봉 밴드 (단위: 만원)"""

SALARY_BANDS = [
    # (최소 연차, 최대 연차, 직급, 밴드 하한, 밴드 상한)
    (0, 2, "사원", 3600, 4500),
    (3, 5, "대리", 4500, 5800),
    (6, 9, "과장", 5800, 7500),
    (10, 14, "차장", 7500, 9500),
    (15, 99, "부장", 9500, 12000),
]

def find_band(years_of_exp: int) -> tuple[str, int, int]:
    for low, high, grade, band_min, band_max in SALARY_BANDS:
        if low <= years_of_exp <= high:
            return grade, band_min, band_max
    raise ValueError(f"연차가 올바르지 않습니다: {years_of_exp}")

def evaluate_salary(years_of_exp: int, desired_salary: int | None) -> dict:
    """희망 연봉이 연차에 맞는 직급 밴드를 초과/부합/미달하는지 판별합니다."""
    grade, band_min, band_max = find_band(years_of_exp)
    result = {
        "years_of_exp": years_of_exp,
        "grade": grade,
        "band_min": band_min,
        "band_max": band_max,
        "desired_salary": desired_salary,
    }
    if desired_salary is None:
        return {**result, "status": "미기재", "excess_rate": 0.0,
                "message": f"희망 연봉 미기재. {grade} 밴드 {band_min}~{band_max}만원 기준으로 협의 필요"}

    if desired_salary > band_max:
        rate = round((desired_salary - band_max) / band_max * 100, 1)
        return {**result, "status": "초과", "excess_rate": rate,
                "message": f"희망 {desired_salary}만원은 {grade} 밴드 상한 {band_max}만원을 {rate}% 초과"}
    if desired_salary < band_min:
        return {**result, "status": "미달", "excess_rate": 0.0,
                "message": f"희망 {desired_salary}만원은 {grade} 밴드 하한 {band_min}만원보다 낮음"}
    return {**result, "status": "부합", "excess_rate": 0.0,
            "message": f"희망 {desired_salary}만원은 {grade} 밴드 {band_min}~{band_max}만원 안"}
