from dataclasses import dataclass

from studynotes.ai.checkpoints.manager import CheckpointStore
from studynotes.ai.contracts import GenerationRequest, Message, ProviderResponse, TokenUsage
from studynotes.ai.workflow import StageSpec, WorkflowRunner


@dataclass
class CountingRouter:
    calls: int = 0
    fail_on: str | None = None
    last_request: object | None = None
    route_config: str = "route-a"

    def execute(self, request):
        self.calls += 1
        self.last_request = request
        if request.messages[0].content == self.fail_on:
            raise RuntimeError("synthetic interruption")
        return ProviderResponse(
            str(request.messages[0].content), "fake", "fake-model", TokenUsage(2, 3)
        )

    def routing_fingerprint(self):
        return self.route_config


def _stage(name, text):
    return StageSpec(name, GenerationRequest(None, (Message("user", text),)))


def test_completed_stages_are_restored_without_repeating_provider_requests(tmp_path):
    router = CountingRouter()
    workflow = WorkflowRunner(router, CheckpointStore(tmp_path))
    stages = (_stage("extract", "source"), _stage("outline", "notes"))

    first = workflow.run("study-run", stages)
    resumed = workflow.run("study-run", stages)

    assert [result.text for result in first] == ["source", "notes"]
    assert [result.text for result in resumed] == ["source", "notes"]
    assert router.calls == 2
    assert router.last_request.run_id == "study-run"
    assert router.last_request.stage == "outline"


def test_interrupted_workflow_keeps_earlier_stage_and_resumes_failed_stage(tmp_path):
    router = CountingRouter(fail_on="outline")
    workflow = WorkflowRunner(router, CheckpointStore(tmp_path))
    stages = (_stage("extract", "source"), _stage("outline", "outline"))

    try:
        workflow.run("study-run", stages)
    except RuntimeError:
        pass
    router.fail_on = None
    results = workflow.run("study-run", stages)

    assert router.calls == 3
    assert [result.text for result in results] == ["source", "outline"]


def test_changed_stage_input_invalidates_its_checkpoint(tmp_path):
    router = CountingRouter()
    workflow = WorkflowRunner(router, CheckpointStore(tmp_path))

    workflow.run("study-run", (_stage("extract", "original"),))
    updated = workflow.run("study-run", (_stage("extract", "updated"),))

    assert router.calls == 2
    assert updated[0].text == "updated"


def test_changed_model_route_invalidates_checkpoint(tmp_path):
    router = CountingRouter()
    workflow = WorkflowRunner(router, CheckpointStore(tmp_path))
    stages = (_stage("outline", "same input"),)

    workflow.run("study-run", stages)
    router.route_config = "route-b"
    workflow.run("study-run", stages)

    assert router.calls == 2


def test_checkpoint_paths_cannot_escape_run_directory(tmp_path):
    store = CheckpointStore(tmp_path)

    assert store.path_for("../private") == (tmp_path / "private.json").resolve()
    assert store.path_for("run/../../private").parent == tmp_path.resolve()
