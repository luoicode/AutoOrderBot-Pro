const GEMINI_API_KEY = "REPLACE_WITH_YOUR_GEMINI_API_KEY";

// ======= Tab Management =======
const tabAnalyze = document.getElementById("tabAnalyze");
const tabLast = document.getElementById("tabLast");
const analyzeTab = document.getElementById("analyzeTab");
const lastTab = document.getElementById("lastTab");

function switchTab(tabName) {
  if (tabName === "analyze") {
    tabAnalyze.classList.add("active");
    tabLast.classList.remove("active");
    analyzeTab.classList.remove("hidden");
    lastTab.classList.add("hidden");
  } else {
    tabLast.classList.add("active");
    tabAnalyze.classList.remove("active");
    lastTab.classList.remove("hidden");
    analyzeTab.classList.add("hidden");
    loadLastResult();
  }
  chrome.storage.local.set({ lastTab: tabName });
}

tabAnalyze.addEventListener("click", () => switchTab("analyze"));
tabLast.addEventListener("click", () => switchTab("last"));

// ======= Analyze Function =======
document.getElementById("analyzeBtn").addEventListener("click", async () => {
  const inputText = document.getElementById("inputText").value.trim();
  const outputDiv = document.getElementById("output");
  const copyBtn = document.getElementById("copyBtn");

  if (!GEMINI_API_KEY || GEMINI_API_KEY.includes("REPLACE_WITH")) {
    outputDiv.textContent = "⚠️ Please set your Gemini API key in popup.js";
    outputDiv.className = "output error";
    return;
  }

  if (!inputText) {
    outputDiv.textContent = "⚠️ Please paste customer message first!";
    outputDiv.className = "output error";
    return;
  }

  outputDiv.textContent = "⏳ Analyzing with Gemini AI...";
  outputDiv.className = "output loading";
  copyBtn.style.display = "none";

  try {
    const response = await fetch(
      `https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=${GEMINI_API_KEY}`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          contents: [
            {
              parts: [
                {
                  text: `You are an expert AI for Philippines e-commerce orders.\n\nEXTRACT and COMPLETE all fields from this customer message. Use Philippines geographic knowledge to infer missing information.\n\nCRITICAL: Output MUST follow this EXACT format:\n- Name: [full name]\n- Phone: [phone number]\n- Address: [complete address]\n- Combo: [combo number]\n- Province: [province]\n- City: [city]\n- Barangay: [barangay]\n- Landmark: [landmark or "None"]\n\nCOMBO EXTRACTION RULES (PRICE & QUANTITY MAPPING):\n\nPRICE RANGES → COMBO:\n• 500-699 pesos → Combo: 5 (giá chuẩn: 599₱)\n• 1000-1199 pesos → Combo: 10 (giá chuẩn: 1099₱)\n• 1400-1599 pesos → Combo: 15 (giá chuẩn: 1499₱)\n• 1800-1999 pesos → Combo: 20 (giá chuẩn: 1899₱)\n\nQUANTITY PATTERNS → COMBO:\n• "Buy 5 get 5" = 5 (tổng 10 sản phẩm)\n• "Buy 10 get 10" = 10 (tổng 20 sản phẩm)\n• "Buy 7 get 7" = 7 (tổng 14 sản phẩm)\n• "Buy 9 get 9" = 9 (tổng 18 sản phẩm)\n• "X boxes" = X (X số lượng)\n• "X pcs" = X (X số lượng)\n\nPRIORITY: PRICE > QUANTITY\nIf both price and quantity mentioned, use PRICE-based combo.\n\nSPECIAL RULES:\n1. PHONE NUMBER: Remove ALL dashes, spaces, and special characters\n   (0915-607-52-51 → 09156075251, 0915 607 5251 → 09156075251)\n2. NCR PROVINCE: Convert "NCR", "National Capital Region" to "Metro Manila" for PROVINCE field\n3. MANILA CITIES: For cities in NCR like Pasig, Quezon City, Makati, Manila, Taguig → Province: Metro Manila\n\nGEOGRAPHIC RULES:\n1. If address mentions places like "Bicutan", "Taguig", "Manila" - infer the full geographic hierarchy\n2. Province and City must be valid Philippines locations\n3. If landmark missing, use "None"\n4. NEVER leave any field blank - use inference when needed\n\nCustomer message: "${inputText}"`
                }
              ]
            }
          ]
        })
      }
    );

    const data = await response.json();
    const result = data?.candidates?.[0]?.content?.parts?.[0]?.text || "❌ No response from Gemini AI";

    outputDiv.textContent = result;
    outputDiv.className = "output success";
    copyBtn.style.display = "block";

    saveLastResult(result);
  } catch (error) {
    console.error("Analysis error:", error);
    outputDiv.textContent = "❌ Error analyzing message. Check console.";
    outputDiv.className = "output error";
  }
});

// ======= Copy Function =======
document.getElementById("copyBtn").addEventListener("click", async () => {
  const result = document.getElementById("output").textContent;
  await copyToClipboard(result, document.getElementById("copyBtn"));
});

async function copyToClipboard(result, button) {
  try {
    await navigator.clipboard.writeText(result);
    const originalText = button.textContent;
    button.textContent = "✅ Copied! Run Python Bot";
    button.style.background = "#17a2b8";

    setTimeout(() => {
      button.textContent = originalText;
      button.style.background = "#28a745";
    }, 2000);
  } catch (error) {
    alert("❌ Copy failed: " + error);
  }
}

// ======= Last Result Management =======
function saveLastResult(result) {
  chrome.storage.local.set({ lastResult: result });
}

function loadLastResult() {
  chrome.storage.local.get("lastResult", (data) => {
    const lastOutput = document.getElementById("lastOutput");
    if (data.lastResult) {
      lastOutput.textContent = data.lastResult;
      lastOutput.className = "output success";
    } else {
      lastOutput.textContent = "No previous analysis yet.";
      lastOutput.className = "output";
    }
  });
}

// ======= Initialize Extension =======
chrome.storage.local.get(["lastTab", "lastResult"], (data) => {
  const lastTabName = data.lastTab || "analyze";
  switchTab(lastTabName);

  if (lastTabName === "analyze" && data.lastResult) {
    document.getElementById("output").textContent = data.lastResult;
    document.getElementById("output").className = "output success";
    document.getElementById("copyBtn").style.display = "block";
  }
});
