from screening.application.service import CandidateScreeningService

def provide_screening_service() -> CandidateScreeningService:
    raise NotImplementedError("CandidateScreeningService가 바인딩되지 않았습니다.")
