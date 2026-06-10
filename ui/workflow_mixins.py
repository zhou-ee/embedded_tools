from ui.source_bootstrap_mixins import SourceBootstrapMixin
from ui.source_ui_mixins import SourceUiMixin
from ui.project_config_mixins import ProjectConfigMixin
from ui.editor_management_mixins import EditorManagementMixin
from ui.search_navigation_mixins import SearchNavigationMixin
from ui.clangd_mixins import ClangdIntegrationMixin
from ui.code_quality_mixins import CodeQualityMixin


class SourceWorkflowMixin(
    SourceBootstrapMixin,
    SourceUiMixin,
    ProjectConfigMixin,
    EditorManagementMixin,
    SearchNavigationMixin,
    ClangdIntegrationMixin,
    CodeQualityMixin,
):
    pass
