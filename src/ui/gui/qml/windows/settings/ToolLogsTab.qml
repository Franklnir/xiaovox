// MCP Tool Call History & Runtime Logs Tab
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../theme"
import "../../controls"

ScrollView {
    id: root
    clip: true

    property var toolEntries: {
        try {
            return settingsModel ? JSON.parse(settingsModel.toolLogsJson || "[]") : []
        } catch (e) {
            return []
        }
    }

    readonly property var levelOptions: ["ALL", "INFO", "WARNING", "ERROR"]

    ColumnLayout {
        width: root.availableWidth
        spacing: Theme.spacingLg

        RowLayout {
            Layout.fillWidth: true
            Text {
                text: "Tool Call Logs & Diagnostics"
                font.pixelSize: Theme.fontSizeXl
                font.weight: Font.DemiBold
                color: Theme.textPrimary
            }
            Item { Layout.fillWidth: true }
            Button {
                text: "Refresh"
                onClicked: if (settingsModel) settingsModel.refreshToolLogs()
            }
            Button {
                text: "Clear History"
                onClicked: if (settingsModel) settingsModel.clearToolLogs()
            }
        }

        // Summary Bar
        Rectangle {
            Layout.fillWidth: true
            height: 40
            radius: Theme.radiusSm
            color: Theme.backgroundSecondary
            border.color: Theme.border
            border.width: 1

            Text {
                anchors.verticalCenter: parent.verticalCenter
                anchors.left: parent.left
                anchors.leftMargin: 12
                text: settingsModel ? settingsModel.toolStatsSummary : "No MCP tool calls recorded yet."
                font.pixelSize: Theme.fontSizeSm
                font.weight: Font.Medium
                color: Theme.textPrimary
            }
        }

        // MCP Tool Calls
        ColumnLayout {
            Layout.fillWidth: true
            spacing: Theme.spacingSm

            Text {
                text: "Recent MCP Tool Executions (Success / Failed)"
                font.pixelSize: Theme.fontSizeMd
                font.weight: Font.Medium
                color: Theme.textSecondary
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 190
                radius: Theme.radiusSm
                color: Theme.backgroundSecondary
                border.color: Theme.border
                border.width: 1
                clip: true

                Text {
                    anchors.centerIn: parent
                    visible: root.toolEntries.length === 0
                    text: "No MCP tool calls recorded yet. Invoke any tool to see live results here."
                    font.pixelSize: Theme.fontSizeSm
                    color: Theme.textPlaceholder
                }

                ListView {
                    anchors.fill: parent
                    anchors.margins: 8
                    spacing: 6
                    model: root.toolEntries
                    clip: true

                    delegate: Rectangle {
                        width: ListView.view.width
                        height: entryCol.implicitHeight + 14
                        radius: Theme.radiusSm
                        color: Theme.background
                        border.color: Theme.border
                        border.width: 1

                        ColumnLayout {
                            id: entryCol
                            anchors.fill: parent
                            anchors.margins: 7
                            spacing: 3

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 8

                                Rectangle {
                                    width: 62
                                    height: 20
                                    radius: 10
                                    color: modelData.status === "success" ? "#dcfce7" : "#fee2e2"
                                    Text {
                                        anchors.centerIn: parent
                                        text: modelData.status === "success" ? "SUCCESS" : "FAILED"
                                        font.pixelSize: 10
                                        font.weight: Font.Bold
                                        color: modelData.status === "success" ? "#15803d" : "#b91c1c"
                                    }
                                }

                                Text {
                                    text: modelData.tool || "unknown"
                                    font.pixelSize: Theme.fontSizeSm
                                    font.weight: Font.Medium
                                    color: Theme.textPrimary
                                    Layout.fillWidth: true
                                    elide: Text.ElideRight
                                }

                                Text {
                                    text: (modelData.duration_ms || 0) + " ms · " + (modelData.ts || "")
                                    font.pixelSize: Theme.fontSizeXs
                                    color: Theme.textPlaceholder
                                }
                            }

                            Text {
                                visible: Boolean(modelData.error && modelData.error.length > 0)
                                Layout.fillWidth: true
                                text: "Error: " + (modelData.error || "")
                                font.pixelSize: Theme.fontSizeXs
                                color: Theme.error
                                wrapMode: Text.Wrap
                            }
                        }
                    }
                }
            }
        }

        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.divider }

        // Runtime Logs
        ColumnLayout {
            Layout.fillWidth: true
            spacing: Theme.spacingSm

            RowLayout {
                Layout.fillWidth: true
                Text {
                    text: "Runtime Application Logs"
                    font.pixelSize: Theme.fontSizeMd
                    font.weight: Font.Medium
                    color: Theme.textSecondary
                }
                Item { Layout.fillWidth: true }
                XComboBox {
                    Layout.preferredWidth: 120
                    model: root.levelOptions
                    currentIndex: {
                        var cur = settingsModel ? settingsModel.runtimeLogLevel : "ALL"
                        var idx = root.levelOptions.indexOf(cur)
                        return idx >= 0 ? idx : 0
                    }
                    onActivated: function(idx) {
                        if (settingsModel && idx >= 0 && idx < root.levelOptions.length) {
                            settingsModel.runtimeLogLevel = root.levelOptions[idx]
                        }
                    }
                }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 180
                radius: Theme.radiusSm
                color: Theme.backgroundSecondary
                border.color: Theme.border
                border.width: 1
                clip: true

                ScrollView {
                    anchors.fill: parent
                    anchors.margins: 8
                    TextArea {
                        readOnly: true
                        text: settingsModel ? settingsModel.runtimeLogsText : ""
                        font.family: "Consolas"
                        font.pixelSize: 11
                        color: Theme.textPrimary
                        wrapMode: TextArea.WrapAnywhere
                        background: null
                    }
                }
            }
        }

        Item { Layout.fillHeight: true }
    }
}
