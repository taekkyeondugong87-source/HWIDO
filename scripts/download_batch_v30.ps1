# HWIDO v30.0 — Desktop PDF 코퍼스 배치 (25권)
$pdfDir = "$env:USERPROFILE\Desktop\hwido_pdf_corpus"
New-Item -ItemType Directory -Path $pdfDir -Force | Out-Null
Set-Location $pdfDir

$batch_v30 = @{
  "40_walker_why_we_sleep.pdf"      = "https://icrrd.com/public/media/16-05-2021-080425Why-We-Sleep-Unlocking-the-Power-of-Sleep.pdf"
  "41_korean_sleep_trends.pdf"      = "https://www.thejcn.com/pdf/10.3988/jcn.2022.0268"
  "42_korean_weekend_sleep.pdf"     = "https://www.jkms.org/pdf/10.3346/jkms.2025.40.e211"
  "43_korean_smartwatch_sleep.pdf"  = "https://www.e-jsm.org/upload/jsm-250001.pdf"
  "44_duhigg_power_of_habit.pdf"    = "https://jonudell.net/h/power-of-habit.pdf"
  "45_duhigg_habit_ch1.pdf"         = "https://charlesduhigg.com/wp-content/uploads/2025/01/Power-of-Habit-Chapter-One.pdf"
  "46_newport_deep_work.pdf"        = "https://cpcglobal.org/publications/Deep%20Work.pdf"
  "47_newport_deep_work_v2.pdf"     = "https://kamahlsimon.com/wp-content/uploads/2023/02/Deep-Work-by-Cal-Newport.pdf.pdf"
  "48_pink_drive_motivation.pdf"    = "https://meridiancoaching.ca/wp-content/uploads/2018/08/Drive-by-Daniel-Pink.pdf"
  "49_dweck_mindset_full.pdf"       = "https://togetherthevoice.org/wp-content/uploads/2024/06/Mindset_-The-New-Psychology-of-Success.pdf"
  "50_dweck_growth_mindset.pdf"     = "https://impactnw.org/wp-content/uploads/2018/11/Growth-Mindset-1.pdf"
  "51_dweck_mindsets_summary.pdf"   = "https://thi.ucsc.edu/wp-content/uploads/2015/12/Carol-Dweck-Mindset-The-Mindsets-copy.pdf"
  "52_epstein_range_generalists.pdf"= "https://pdfcoffee.com/download/2019-range-by-david-epstein-why-generalists-triumph-in-a-specialized-world-riverhead-books-2-pdf-free.html"
  "53_harari_sapiens.pdf"           = "https://cpcglobal.org/publications/Sapiens%20A%20Brief%20History%20of%20Humankind.pdf"
  "54_harari_sapiens_ethz.pdf"      = "https://ethz.ch/content/dam/ethz/special-interest/usys/ites/ecosystem-management-dam/documents/EducationDOC/Readings_DOC/sapiens.pdf"
  "55_korean_cbt_overview.pdf"      = "https://www.accesson.kr/healthpsy/assets/pdf/18833/journal-14-4-677.pdf"
  "56_korean_mbct_depression.pdf"   = "https://www.kais99.org/jkais/journal/Vol18No07/vol18no07p27.pdf"
  "57_korean_cbt_teen_stress.pdf"   = "https://aahiinfo.org/wp-content/uploads/2022/07/Toolkit3_Korean.June2022.pdf"
  "58_korean_cbt_delinquent.pdf"    = "https://accesson.kr/kjfp/assets/pdf/20117/journal-1-1-77.pdf"
  "59_korean_pastoral_cbt.pdf"      = "https://www.puts.ac.kr/js_nondan/files/%EB%B3%B8%EB%AC%B8_46-3_7%EC%9D%B4%EC%B0%BD%EA%B7%9C.pdf"
  "60_cfpb_kor_eng_finance.pdf"     = "https://files.consumerfinance.gov/f/documents/cfpb_adult-fin-ed_korean-style-guide-glossary.pdf"
  "61_irs_kor_eng_tax.pdf"          = "https://www.irs.gov/pub/irs-pdf/p850enkr.pdf"
  "62_korean_sophora_sleep.pdf"     = "https://koreascience.kr/article/JAKO201719558339447.pdf"
  "63_korean_passiflora_sleep.pdf"  = "https://e-nps.or.kr/xml/38086/38086.pdf"
  "64_pink_drive_alt_link.pdf"      = "http://103.203.175.90:81/fdScript/RootOfEBooks/E%20Book%20collection%20-%202023%20-%20B/RARE%20E-BOOKS/Drive_The_Surprising_Truth_about_What_Motivates_Us_by_Daniel_H_Pink.pdf"
}

$ok = 0; $fail = 0; $skip = 0
foreach ($file in $batch_v30.Keys) {
  $url = $batch_v30[$file]
  $dest = Join-Path $pdfDir $file
  if (Test-Path $dest) {
    $b = [System.IO.File]::ReadAllBytes($dest)[0..4]
    $sig = -join ($b | ForEach-Object { '{0:X2}' -f $_ })
    if ($sig -like "255044*") {
      Write-Host "Already exists: $file" -ForegroundColor DarkGray
      $skip++
      continue
    }
    Remove-Item $dest -Force
  }
  Write-Host "Downloading $file..." -ForegroundColor Cyan
  try {
    Invoke-WebRequest -Uri $url -OutFile $dest -UserAgent "Mozilla/5.0" -TimeoutSec 90 -ErrorAction Stop
    $len = (Get-Item $dest).Length
    if ($len -lt 1024) { Remove-Item $dest -Force; throw "suspiciously small ($len bytes)" }
    Write-Host "  OK: $file ($len bytes)" -ForegroundColor Green
    $ok++
  } catch {
    Write-Host "  FAIL: $file ($($_.Exception.Message))" -ForegroundColor Yellow
    $fail++
  }
}
$sum = (Get-ChildItem $pdfDir -Filter *.pdf -ErrorAction SilentlyContinue | Measure-Object -Property Length -Sum)
Write-Host "`nDone: ok=$ok fail=$fail skip=$skip | PDFs=$($sum.Count) totalMB=$([math]::Round($sum.Sum/1MB,1)) dir=$pdfDir" -ForegroundColor Magenta
