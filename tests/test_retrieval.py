from app.retrieval import HistoryRetriever, load_history


def test_search_burst():
    retriever = HistoryRetriever(load_history("data/history.jsonl"))
    results = retriever.search("Unexpected burst length: exp=16 got=4", k=3)
    assert results[0]["case"]["error_code"] == "AXI_BURST_LEN"
    assert results[0]["score"] > 0


def test_search_timeout():
    retriever = HistoryRetriever(load_history("data/history.jsonl"))
    results = retriever.search("Timeout waiting for response", k=3)
    assert results[0]["case"]["error_code"] == "UVM_FATAL_TIMEOUT"
