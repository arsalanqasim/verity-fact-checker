from http.client import HTTPConnection
from http.server import HTTPServer
from threading import Thread
from scripts.monitor_agent import handler
from src.pipeline.usage_monitor import MODEL, write_run


def test_monitor_responds_to_new_records(tmp_path):
    log = tmp_path / "events.jsonl"
    log.touch()
    with HTTPServer(("127.0.0.1", 0), handler(log, 24, .01)) as httpd:
        def get(host=None):
            thread = Thread(target=httpd.handle_request)
            thread.start()
            c = HTTPConnection("127.0.0.1", httpd.server_port, timeout=5)
            try:
                c.request("GET", "/", headers={"Host":host} if host else {})
                response = c.getresponse()
                return response.status, response.read().decode()
            finally:
                c.close()
                thread.join(timeout=5)
        assert "Waiting for requests" in get()[1]
        write_run(log, MODEL, 300, True, [dict(stage="planning", input_tokens=100000,
                  output_tokens=100, claim="do not display this")])
        status, page = get()
        assert status == 200 and "Budget threshold reached" in page
        assert "do not display this" not in page and "$0.025150" in page
        assert get("example.com")[0] == 404
        log.write_text("{incomplete")
        assert get()[0] == 503
