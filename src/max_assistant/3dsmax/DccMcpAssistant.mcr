macroScript DccBuddyAssistant
    category:"DCC Buddy"
    buttonText:"DCC Buddy"
    toolTip:"Open DCC Buddy for 3ds Max"
    autoUndoEnabled:false
(
    on execute do python.Execute "import max_assistant; max_assistant.open_assistant()"
)
