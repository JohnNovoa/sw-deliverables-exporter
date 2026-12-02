Attribute VB_Name = "ExportDXF1"
' Flat pattern DXF export of the active sheet metal part.
'
' Called by SW Deliverables Exporter through RunMacro2 (module ExportDXF1, procedure main).
' The target file path is read from:
'     %TEMP%\sw-deliverables-exporter\dxf_output_path.txt
' Messages go to the Immediate window (Debug.Print) so batch runs never stop on a dialog.

Option Explicit

Const EXCHANGE_FILE As String = "dxf_output_path.txt"

' Sheet metal export options (bit mask): 1 = flat pattern geometry, 4 = bend lines
Const SHEET_METAL_OPTIONS As Long = 1 + 4

Dim swApp As SldWorks.SldWorks
Dim swModel As SldWorks.ModelDoc2
Dim swPart As SldWorks.PartDoc

Sub main()

    Set swApp = Application.SldWorks
    Set swModel = swApp.ActiveDoc

    If swModel Is Nothing Then
        Debug.Print "ERROR: No active document."
        Exit Sub
    End If

    If swModel.GetType <> swDocPART Then
        Debug.Print "ERROR: The active document is not a part."
        Exit Sub
    End If

    Set swPart = swModel

    Dim modelPath As String
    modelPath = swModel.GetPathName

    If modelPath = "" Then
        Debug.Print "ERROR: The part must be saved before exporting a DXF."
        Exit Sub
    End If

    Dim outputPath As String
    outputPath = ReadOutputPath(EXCHANGE_FILE)

    If outputPath = "" Then
        Debug.Print "ERROR: DXF output path not found in " & ExchangeFolder() & EXCHANGE_FILE
        Exit Sub
    End If

    swModel.ForceRebuild3 False

    ' Find the flat pattern by its internal type (language independent) and unsuppress it
    If Not PrepareFlatPattern(swModel) Then
        Debug.Print "WARNING: No FlatPattern feature found. Trying ExportToDWG2 anyway."
    End If

    Dim alignment(11) As Double
    Dim views As Variant
    Dim status As Boolean

    views = Empty

    status = swPart.ExportToDWG2( _
        outputPath, _
        modelPath, _
        swExportToDWG_e.swExportToDWG_ExportSheetMetal, _
        True, _
        alignment, _
        False, _
        False, _
        SHEET_METAL_OPTIONS, _
        views _
    )

    If status Then
        Debug.Print "DXF exported: " & outputPath
    Else
        Debug.Print "ERROR: DXF export failed. Path: " & outputPath & _
                    " | Check that the part has a valid flat pattern."
    End If

End Sub

Function PrepareFlatPattern(model As SldWorks.ModelDoc2) As Boolean

    Dim feat As SldWorks.Feature
    Set feat = model.FirstFeature

    PrepareFlatPattern = False

    Do While Not feat Is Nothing

        If IsFlatPatternFeature(feat) Then
            UnsuppressFeature feat
            PrepareFlatPattern = True
            Exit Function
        End If

        If CheckSubFeatures(feat) Then
            PrepareFlatPattern = True
            Exit Function
        End If

        Set feat = feat.GetNextFeature

    Loop

End Function

Function CheckSubFeatures(parentFeat As SldWorks.Feature) As Boolean

    Dim subFeat As SldWorks.Feature
    Set subFeat = parentFeat.GetFirstSubFeature

    CheckSubFeatures = False

    Do While Not subFeat Is Nothing

        If IsFlatPatternFeature(subFeat) Then
            UnsuppressFeature subFeat
            CheckSubFeatures = True
            Exit Function
        End If

        If CheckSubFeatures(subFeat) Then
            CheckSubFeatures = True
            Exit Function
        End If

        Set subFeat = subFeat.GetNextSubFeature

    Loop

End Function

Sub UnsuppressFeature(feat As SldWorks.Feature)

    Debug.Print "Flat pattern found: " & feat.Name & " (" & feat.GetTypeName2 & ")"

    On Error Resume Next
    feat.SetSuppression2 swUnSuppressFeature, swThisConfiguration, Empty
    On Error GoTo 0

End Sub

Function IsFlatPatternFeature(feat As SldWorks.Feature) As Boolean

    Dim typeName As String
    Dim featName As String

    typeName = LCase(feat.GetTypeName2)
    featName = LCase(feat.Name)

    ' Internal type name: works in any SOLIDWORKS language
    If typeName = "flatpattern" Then
        IsFlatPatternFeature = True
        Exit Function
    End If

    ' Fallback on visible names (English / Spanish)
    IsFlatPatternFeature = _
        (InStr(featName, "flat") > 0 And InStr(featName, "pattern") > 0) Or _
        (InStr(featName, "chapa") > 0 And InStr(featName, "desplegada") > 0) Or _
        (InStr(featName, "patron") > 0 And InStr(featName, "plano") > 0)

End Function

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
