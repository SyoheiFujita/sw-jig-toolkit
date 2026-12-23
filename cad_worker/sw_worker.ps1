<#
.SYNOPSIS
  SOLIDWORKS 2024 Zero-Install Queue Worker (Windows PowerShell 5.1)
  No installation, no Administrator privileges, no open ports required.

.USAGE
  powershell.exe -ExecutionPolicy Bypass -File .\cad_worker\sw_worker.ps1
  powershell.exe -ExecutionPolicy Bypass -File .\cad_worker\sw_worker.ps1 -QueueDir "D:\work\sw_queue"
#>
param(
    [string]$QueueDir = "$env:USERPROFILE\sw_queue",
    [string]$SwRedist = "C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\api\redist",
    [int]$PollIntervalMs = 250
)

$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $QueueDir | Out-Null

# SW2024同梱 Interop DLL をインメモリ参照（PowerShell 5.1 互換の C# 5.0 構文のみ使用）
$csharp = @"
using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

public class SwJigRunner {
    public static SldWorks GetSw() {
        try {
            return (SldWorks)Marshal.GetActiveObject("SldWorks.Application.32");
        } catch {
            return (SldWorks)Marshal.GetActiveObject("SldWorks.Application");
        }
    }

    public static Hashtable Ping() {
        SldWorks sw = GetSw();
        var res = new Hashtable();
        res["ok"] = true;
        res["action"] = "ping";
        res["revision"] = sw.RevisionNumber();
        ModelDoc2 active = (ModelDoc2)sw.ActiveDoc;
        res["active_doc"] = active != null ? active.GetPathName() : "";
        return res;
    }

    public static Hashtable RebuildAndCheck(string docPath, Hashtable equations, string configName, bool saveDoc) {
        var result = new Hashtable();
        SldWorks sw = GetSw();
        int docType = docPath.ToLower().EndsWith(".sldasm")
            ? (int)swDocumentTypes_e.swDocASSEMBLY
            : (int)swDocumentTypes_e.swDocPART;

        ModelDoc2 model = (ModelDoc2)sw.ActiveDoc;
        if (model == null || !string.Equals(model.GetPathName(), docPath, StringComparison.OrdinalIgnoreCase)) {
            int errs = 0;
            int warns = 0;
            model = sw.OpenDoc6(
                docPath,
                docType,
                (int)swOpenDocOptions_e.swOpenDocOptions_Silent,
                "",
                ref errs,
                ref warns
            );
            if (model == null) {
                throw new Exception("OpenDoc6 failed: errors=" + errs + ", warnings=" + warns);
            }
        }

        ModelView view = (ModelView)model.ActiveView;
        FeatureManager fm = model.FeatureManager;
        sw.CommandInProgress = true;
        try {
            if (view != null) view.EnableGraphicsUpdate = false;
            fm.EnableFeatureTree = false;

            if (!string.IsNullOrEmpty(configName)) {
                model.ShowConfiguration2(configName);
            }

            // 1. グローバル変数の一括更新
            int updatedEq = 0;
            if (equations != null && equations.Count > 0) {
                EquationMgr eqMgr = model.GetEquationMgr();
                int count = eqMgr.GetCount();
                for (int i = 0; i < count; i++) {
                    string raw = eqMgr.get_Equation(i);
                    int idx = raw.IndexOf('=');
                    if (idx > 0) {
                        string name = raw.Substring(0, idx).Trim().Trim('"');
                        if (equations.ContainsKey(name)) {
                            eqMgr.set_Equation(i, "\"" + name + "\" = " + equations[name].ToString());
                            updatedEq++;
                        }
                    }
                }
                eqMgr.EvaluateAll();
            }

            // 2. 一括再構築
            bool rebuilt = model.ForceRebuild3(false);

            // 3. フィーチャーエラー収集
            var featErrors = new List<Hashtable>();
            Feature feat = (Feature)model.FirstFeature();
            while (feat != null) {
                bool isWarn = false;
                int code = feat.GetErrorCode2(out isWarn);
                if (code != 0) {
                    var item = new Hashtable();
                    item["feature"] = feat.Name;
                    item["error_code"] = code;
                    item["is_warning"] = isWarn;
                    featErrors.Add(item);
                }
                feat = (Feature)feat.GetNextFeature();
            }

            // 4. アセンブリ干渉チェック
            var interferences = new List<Hashtable>();
            if (docType == (int)swDocumentTypes_e.swDocASSEMBLY) {
                AssemblyDoc assy = (AssemblyDoc)model;
                InterferenceDetectionMgr imgr = assy.InterferenceDetectionManager;
                imgr.TreatCoincidenceAsInterference = false;
                imgr.TreatSubAssembliesAsComponents = true;
                imgr.IncludeMultibodyPartInterferences = true;
                imgr.UseTransform = true;

                object[] ints = (object[])imgr.GetInterferences();
                if (ints != null) {
                    foreach (object obj in ints) {
                        IInterference it = (IInterference)obj;
                        var comps = new List<string>();
                        object[] compObjs = (object[])it.Components;
                        if (compObjs != null) {
                            foreach (object c in compObjs) {
                                comps.Add(((Component2)c).Name2);
                            }
                        }
                        var row = new Hashtable();
                        row["components"] = comps.ToArray();
                        row["volume_mm3"] = Math.Round(it.Volume * 1e9, 4);
                        interferences.Add(row);
                    }
                }
                imgr.Done();
            }

            // 5. 寸法・公差抽出（参照渡し不要の GetMinValue2 / GetMaxValue2 を使用）
            var dims = new List<Hashtable>();
            feat = (Feature)model.FirstFeature();
            while (feat != null) {
                DisplayDimension disp = (DisplayDimension)feat.GetFirstDisplayDimension();
                while (disp != null) {
                    Dimension dim = (Dimension)disp.GetDimension2(0);
                    if (dim != null) {
                        DimensionTolerance tol = dim.Tolerance;
                        var d = new Hashtable();
                        d["name"] = dim.FullName;
                        d["value_mm"] = Math.Round(dim.SystemValue * 1000.0, 4);
                        d["tol_type"] = tol != null ? tol.Type : 0;
                        d["tol_min_mm"] = tol != null ? Math.Round(tol.GetMinValue2() * 1000.0, 4) : 0.0;
                        d["tol_max_mm"] = tol != null ? Math.Round(tol.GetMaxValue2() * 1000.0, 4) : 0.0;
                        d["hole_fit"] = tol != null ? tol.GetHoleFitValue() : "";
                        d["shaft_fit"] = tol != null ? tol.GetShaftFitValue() : "";
                        dims.Add(d);
                    }
                    disp = (DisplayDimension)feat.GetNextDisplayDimension(disp);
                }
                feat = (Feature)feat.GetNextFeature();
            }

            if (saveDoc) {
                int sErr = 0;
                int sWarn = 0;
                model.Save3((int)swSaveAsOptions_e.swSaveAsOptions_Silent, ref sErr, ref sWarn);
            }

            result["ok"] = true;
            result["action"] = "rebuild_and_check";
            result["doc_path"] = docPath;
            result["config_name"] = configName != null ? configName : "";
            result["updated_equations"] = updatedEq;
            result["rebuilt"] = rebuilt;
            result["feature_error_count"] = featErrors.Count;
            result["feature_errors"] = featErrors.ToArray();
            result["interference_count"] = interferences.Count;
            result["interferences"] = interferences.ToArray();
            result["dimensions"] = dims.ToArray();
            return result;
        } finally {
            fm.EnableFeatureTree = true;
            if (view != null) view.EnableGraphicsUpdate = true;
            sw.CommandInProgress = false;
        }
    }

    private static string GetStr(Hashtable ht, string key, string fallback) {
        if (ht != null && ht.ContainsKey(key) && ht[key] != null) {
            return ht[key].ToString();
        }
        return fallback;
    }

    private static bool GetBool(Hashtable ht, string key, bool fallback) {
        if (ht != null && ht.ContainsKey(key) && ht[key] != null) {
            bool parsed;
            if (bool.TryParse(ht[key].ToString(), out parsed)) return parsed;
        }
        return fallback;
    }

    public static Hashtable ExportDrawing(Hashtable cfg) {
        var result = new Hashtable();
        var warnings = new List<string>();
        SldWorks sw = GetSw();

        string modelPath = GetStr(cfg, "model_path", "");
        string templatePath = GetStr(cfg, "template_path", "");
        string outputPdfPath = GetStr(cfg, "output_pdf_path", "");
        string outputDrwPath = GetStr(cfg, "output_drw_path", "");
        string bomTemplate = GetStr(cfg, "bom_template_path", "");
        string bomConfig = GetStr(cfg, "bom_configuration", "");
        string holeTemplate = GetStr(cfg, "hole_table_template_path", "");
        string holeOriginName = GetStr(cfg, "hole_origin_name", "");
        string holeFaceName = GetStr(cfg, "hole_face_name", "");
        bool insertAnn = GetBool(cfg, "insert_model_annotations", true);
        bool insertBom = GetBool(cfg, "insert_bom", false);
        bool autoBalloon = GetBool(cfg, "auto_balloon", false);
        bool insertHoleTable = GetBool(cfg, "insert_hole_table", false);
        bool closeAfter = GetBool(cfg, "close_after_export", true);

        if (string.IsNullOrEmpty(modelPath) || !File.Exists(modelPath)) {
            throw new Exception("model_path not found: " + modelPath);
        }
        if (string.IsNullOrEmpty(templatePath) || !File.Exists(templatePath)) {
            throw new Exception("template_path not found: " + templatePath);
        }

        sw.CommandInProgress = true;
        ModelDoc2 drwModel = null;
        try {
            drwModel = (ModelDoc2)sw.NewDocument(templatePath, 0, 0, 0);
            if (drwModel == null) {
                throw new Exception("NewDocument failed for template: " + templatePath);
            }
            DrawingDoc drw = (DrawingDoc)drwModel;

            // 事前定義ビューへ流し込み（無ければ第三角法3面図を自動展開）
            bool predefOk = drw.InsertModelInPredefinedView(modelPath);
            if (!predefOk) {
                drw.Create3rdAngleViews2(modelPath);
                warnings.Add("Predefined views not found; used Create3rdAngleViews2.");
            }

            // 3D側の図面用寸法を一括展開
            if (insertAnn) {
                drw.InsertModelAnnotations3(
                    (int)swImportModelItemsSource_e.swImportModelItemsFromEntireModel,
                    (int)swInsertAnnotation_e.swInsertDimensionsMarkedForDrawing,
                    true,
                    true,
                    false,
                    false
                );
            }

            // 最初のモデルビューを取得（1つ目はシート自体なので NextView を使う）
            View sheetView = (View)drw.GetFirstView();
            View primaryView = sheetView != null ? (View)sheetView.GetNextView() : null;

            // 組図用: BOM 挿入
            if (insertBom && primaryView != null) {
                if (!string.IsNullOrEmpty(bomTemplate) && File.Exists(bomTemplate)) {
                    BomTableAnnotation bom = primaryView.InsertBomTable3(
                        true,
                        0.0,
                        0.0,
                        (int)swBOMConfigurationAnchorType_e.swBOMConfigurationAnchor_TopRight,
                        (int)swBomType_e.swBomType_TopLevelOnly,
                        bomConfig,
                        bomTemplate,
                        false
                    );
                    if (bom == null) {
                        warnings.Add("InsertBomTable3 returned null.");
                    }
                } else {
                    warnings.Add("BOM skipped: bom_template_path missing or not found.");
                }
            }

            // 組図用: 自動バルーン
            if (autoBalloon && primaryView != null) {
                drwModel.ClearSelection2(true);
                bool sel = drwModel.Extension.SelectByID2(
                    primaryView.Name, "DRAWINGVIEW", 0, 0, 0, false, 0, null, 0
                );
                if (sel) {
                    AutoBalloonOptions abOpt = drw.CreateAutoBalloonOptions();
                    abOpt.Layout = (int)swBalloonLayoutType_e.swDetailingBalloonLayout_Square;
                    abOpt.IgnoreMultiple = true;
                    drw.AutoBalloon5(abOpt);
                } else {
                    warnings.Add("AutoBalloon5 skipped: could not select view " + primaryView.Name);
                }
            }

            // 製作部品図用: 穴テーブル（基準頂点 Mark=1、穴面/エッジ Mark=2 が指定されている場合）
            if (insertHoleTable && primaryView != null) {
                if (!string.IsNullOrEmpty(holeTemplate) && File.Exists(holeTemplate) && !string.IsNullOrEmpty(holeOriginName)) {
                    drwModel.ClearSelection2(true);
                    bool s1 = drwModel.Extension.SelectByID2(holeOriginName, "VERTEX", 0, 0, 0, false, 1, null, 0);
                    bool s2 = !string.IsNullOrEmpty(holeFaceName)
                        ? drwModel.Extension.SelectByID2(holeFaceName, "FACE", 0, 0, 0, true, 2, null, 0)
                        : false;
                    if (s1 && s2) {
                        HoleTableAnnotation ht = primaryView.InsertHoleTable2(
                            true,
                            0.0,
                            0.0,
                            (int)swBOMConfigurationAnchorType_e.swBOMConfigurationAnchor_TopLeft,
                            "A",
                            holeTemplate
                        );
                        if (ht == null) warnings.Add("InsertHoleTable2 returned null.");
                    } else {
                        warnings.Add("HoleTable skipped: failed to select origin/face (" + holeOriginName + ", " + holeFaceName + ").");
                    }
                } else {
                    warnings.Add("HoleTable skipped: template or hole_origin_name not provided.");
                }
            }

            drwModel.ForceRebuild3(false);

            // オプション: .SLDDRW 保存
            if (!string.IsNullOrEmpty(outputDrwPath)) {
                string drwDir = Path.GetDirectoryName(outputDrwPath);
                if (!string.IsNullOrEmpty(drwDir) && !Directory.Exists(drwDir)) {
                    Directory.CreateDirectory(drwDir);
                }
                int dErr = 0;
                int dWarn = 0;
                drwModel.Extension.SaveAs3(
                    outputDrwPath,
                    (int)swSaveAsVersion_e.swSaveAsCurrentVersion,
                    (int)swSaveAsOptions_e.swSaveAsOptions_Silent,
                    null,
                    null,
                    ref dErr,
                    ref dWarn
                );
            }

            // PDF 出力
            bool pdfOk = false;
            if (!string.IsNullOrEmpty(outputPdfPath)) {
                string pdfDir = Path.GetDirectoryName(outputPdfPath);
                if (!string.IsNullOrEmpty(pdfDir) && !Directory.Exists(pdfDir)) {
                    Directory.CreateDirectory(pdfDir);
                }
                int pErr = 0;
                int pWarn = 0;
                pdfOk = drwModel.Extension.SaveAs3(
                    outputPdfPath,
                    (int)swSaveAsVersion_e.swSaveAsCurrentVersion,
                    (int)swSaveAsOptions_e.swSaveAsOptions_Silent,
                    null,
                    null,
                    ref pErr,
                    ref pWarn
                );
                if (!pdfOk) {
                    warnings.Add("PDF SaveAs3 returned false: errors=" + pErr + ", warnings=" + pWarn);
                }
            }

            result["ok"] = true;
            result["action"] = "export_drawing";
            result["model_path"] = modelPath;
            result["output_pdf_path"] = outputPdfPath;
            result["pdf_exported"] = pdfOk;
            result["output_drw_path"] = outputDrwPath;
            result["warnings"] = warnings.ToArray();
            return result;
        } finally {
            if (closeAfter && drwModel != null) {
                sw.CloseDoc(drwModel.GetTitle());
            }
            sw.CommandInProgress = false;
        }
    }
}
"@

Add-Type -TypeDefinition $csharp -ReferencedAssemblies @(
    (Join-Path $SwRedist "SolidWorks.Interop.sldworks.dll"),
    (Join-Path $SwRedist "SolidWorks.Interop.swconst.dll")
)

function ConvertTo-Hashtable($psObj) {
    $ht = @{}
    if ($null -ne $psObj) {
        $psObj.PSObject.Properties | ForEach-Object { $ht[$_.Name] = $_.Value }
    }
    return $ht
}

$ReqFile = Join-Path $QueueDir "req.json"
$ResFile = Join-Path $QueueDir "res.json"

Write-Host "[READY] SOLIDWORKS 2024 Jig Worker watching: $QueueDir (Ctrl+C to stop)"

while ($true) {
    if (Test-Path $ReqFile) {
        Start-Sleep -Milliseconds 100
        try {
            $req = Get-Content -Raw -Encoding UTF8 $ReqFile | ConvertFrom-Json
            Remove-Item $ReqFile -Force

            $action = if ($req.action) { $req.action.ToString() } else { "rebuild_and_check" }
            switch ($action) {
                "ping" {
                    $res = [SwJigRunner]::Ping()
                }
                "rebuild_and_check" {
                    $eqTable = ConvertTo-Hashtable $req.equations
                    $saveFlag = if ($null -ne $req.save_doc) { [bool]$req.save_doc } else { $false }
                    $res = [SwJigRunner]::RebuildAndCheck($req.doc_path, $eqTable, $req.config_name, $saveFlag)
                }
                "export_drawing" {
                    $cfgTable = ConvertTo-Hashtable $req
                    $res = [SwJigRunner]::ExportDrawing($cfgTable)
                }
                default {
                    throw "Unsupported action: $action"
                }
            }
        } catch {
            $res = @{
                ok    = $false
                error = $_.Exception.Message
            }
        }

        $tmpFile = "$ResFile.tmp"
        $res | ConvertTo-Json -Depth 6 | Set-Content -Encoding UTF8 $tmpFile
        Move-Item -Force $tmpFile $ResFile
        Write-Host "[DONE] $(Get-Date -Format 'HH:mm:ss') action=$action ok=$($res['ok'])"
    }
    Start-Sleep -Milliseconds $PollIntervalMs
}
