# Part of scripts/sb-agents-dash.py: the Dashboard class statement, joining the dash_*.py mixins.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

# The dashboard class. Its methods live in the dash_*.py parts, in this order.
class Dashboard(
    DashInitMixin,
    DashReloadMixin,
    DashDockerMixin,
    DashJiraBoardMixin,
    DashJiraActionsMixin,
    DashJiraEditMixin,
    DashJiraModalMixin,
    DashRowsViewsMixin,
    DashLegendScrollMixin,
    DashInputMixin,
    DashKeysMouseMixin,
    DashExpandMixin,
    DashQueueOpenMixin,
    DashPanelMixin,
    DashDrawMixin,
    DashDrawRowsMixin,
    DashAwakeMixin,
    DashEditorMixin,
    DashActionsLaunchMixin,
    DashParkLaunchMixin,
    DashGroupsPickersMixin,
    DashPinMoveArchiveMixin,
    DashUndoMixin,
    DashRenameStopMixin,
    DashStuckMixin,
    DashBranchMixin,
    DashSetupMixin,
    DashHelpPromptsMixin,
    DashHelpMemoryMixin,
    DashSettingsModelsMixin,
    DashSettingsTagsSlackMixin,
    DashSettingsMoreMixin,
    DashSettingsValuesMixin,
    DashPrActionsMixin,
    DashPrDiffMixin,
    DashPrReviewZombieMixin,
):
    pass
