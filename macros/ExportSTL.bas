Attribute VB_Name = "ExportSTL1"
' High-quality binary STL export of the active part.
'
' Called by SW Deliverables Exporter through RunMacro2 (module ExportSTL1, procedure main).
' The target file path is read from:
'     %TEMP%\sw-deliverables-exporter\stl_output_path.txt
' The user's STL export preferences are restored after the export.
' Messages go to the Immediate window (Debug.Print) so batch runs never stop on a dialog.

Option Explicit

Const EXCHANGE_FILE As String = "stl_output_path.txt"

' Mesh quality. SOLIDWORKS uses meters and radians internally.
Const STL_DEVIATION_M As Double = 0.000001          ' 0.001 mm
Const STL_ANGLE_TOLERANCE_RAD As Double = 0.01745329252  ' 1 degree
Const STL_QUALITY_CUSTOM As Long = 2

Dim swApp As SldWorks.SldWorks
Dim swModel As SldWorks.ModelDoc2

Sub main()

    Set swApp = Application.SldWorks
    Set swModel = swApp.ActiveDoc

    If swModel Is Nothing Then
        Debug.Print "ERROR: No active document."
        Exit Sub
    End If

    Dim outputPath As String
    outputPath = ReadOutputPath(EXCHANGE_FILE)

    If outputPath = "" Then
        Debug.Print "ERROR: STL output path not found in " & ExchangeFolder() & EXCHANGE_FILE
        Exit Sub
    End If

    ' Remember the user's preferences
    Dim oldBinary As Boolean
    Dim oldQuality As Long
    Dim oldDeviation As Double
    Dim oldAngle As Double

    oldBinary = swApp.GetUserPreferenceToggle(swUserPreferenceToggle_e.swSTLBinaryFormat)
    oldQuality = swApp.GetUserPreferenceIntegerValue(swUserPreferenceIntegerValue_e.swSTLQuality)
    oldDeviation = swApp.GetUserPreferenceDoubleValue(swUserPreferenceDoubleValue_e.swSTLDeviation)
    oldAngle = swApp.GetUserPreferenceDoubleValue(swUserPreferenceDoubleValue_e.swSTLAngleTolerance)

    ' Binary STL with custom high quality
    swApp.SetUserPreferenceToggle swUserPreferenceToggle_e.swSTLBinaryFormat, True
    swApp.SetUserPreferenceIntegerValue swUserPreferenceIntegerValue_e.swSTLQuality, STL_QUALITY_CUSTOM
    swApp.SetUserPreferenceDoubleValue swUserPreferenceDoubleValue_e.swSTLDeviation, STL_DEVIATION_M
    swApp.SetUserPreferenceDoubleValue swUserPreferenceDoubleValue_e.swSTLAngleTolerance, STL_ANGLE_TOLERANCE_RAD

    Dim errors As Long
    Dim warnings As Long
    Dim status As Boolean

    status = swModel.Extension.SaveAs(outputPath, 0, 1, Nothing, errors, warnings)

    ' Restore the user's preferences
    swApp.SetUserPreferenceToggle swUserPreferenceToggle_e.swSTLBinaryFormat, oldBinary
    swApp.SetUserPreferenceIntegerValue swUserPreferenceIntegerValue_e.swSTLQuality, oldQuality
    swApp.SetUserPreferenceDoubleValue swUserPreferenceDoubleValue_e.swSTLDeviation, oldDeviation
    swApp.SetUserPreferenceDoubleValue swUserPreferenceDoubleValue_e.swSTLAngleTolerance, oldAngle

    If status Then
        Debug.Print "STL exported: " & outputPath
    Else
        Debug.Print "ERROR: STL export failed. Path: " & outputPath & _
                    " | Errors: " & errors & " | Warnings: " & warnings
    End If

End Sub

Function ExchangeFolder() As String
    ExchangeFolder = Environ("TEMP") & "\sw-deliverables-exporter\"
End Function

Function ReadOutputPath(fileName As String) As String

    Dim txtPath As String
    txtPath = ExchangeFolder() & fileName

    ReadOutputPath = ""

    If Dir(txtPath) = "" Then
        Exit Function
    End If

    Dim fileNumber As Integer
    Dim outputPath As String

    fileNumber = FreeFile
    Open txtPath For Input As #fileNumber
    Line Input #fileNumber, outputPath
    Close #fileNumber

    ReadOutputPath = Trim(outputPath)

End Function
