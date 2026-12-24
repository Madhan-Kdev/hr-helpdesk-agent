"""LangGraph-orchestrated helpdesk chat endpoint (RAG + MCP employee tools)."""

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse

from app.agents.graph import run_helpdesk_agent
from app.core.config import Settings, get_settings
from app.mcp.client import EmployeeMCPClient, get_mcp_client
from app.schemas.chat import ChatRequest, ChatResponse, SourceCitation
from app.services.rag_service import PolicyRAGService, get_rag_service

router = APIRouter(prefix="/chat", tags=["Chat"])


@router.post(
    "/",
    response_model=ChatResponse,
    status_code=status.HTTP_200_OK,
    summary="Ask an HR/IT policy or employee data question",
)
def ask_helpdesk(
    payload: ChatRequest,
    rag_service: PolicyRAGService = Depends(get_rag_service),
    mcp_client: EmployeeMCPClient = Depends(get_mcp_client),
    settings: Settings = Depends(get_settings),
) -> ChatResponse | JSONResponse:
    """Execute the LangGraph helpdesk workflow and return a grounded response."""
    result_state = run_helpdesk_agent(
        question=payload.question,
        rag_service=rag_service,
        settings=settings,
        mcp_client=mcp_client,
    )

    final_payload = result_state.get("final_response") or {}
    mode = str(final_payload.get("mode", "error"))
    answer = str(final_payload.get("answer", ""))
    sources = [
        SourceCitation(**citation) for citation in final_payload.get("sources", [])
    ]
    model = final_payload.get("model")

    response_model = ChatResponse(
        answer=answer,
        sources=sources,
        mode=mode,
        model=model,
    )

    if mode == "validation_error":
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=response_model.model_dump(),
        )
    if mode == "mcp_unavailable":
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=response_model.model_dump(),
        )
    if mode == "error":
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=response_model.model_dump(),
        )

    return response_model
