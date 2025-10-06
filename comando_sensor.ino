#include <Arduino.h>

// ====== Configuração do sensor de pulso (PPG) ======
const int PULSE_PIN = A0;

// Amostragem fixa via micros() (250 Hz => 4000 us)
const unsigned long SAMPLE_INTERVAL_US = 4000UL;

// Período refratário (evita contagem dupla)
const unsigned long REFRACTORY_MS = 250;   // ~ BPM máx ≈ 240

// Filtros: remoção de DC (baseline) + suavização (EMA)
const float ALPHA_BASE   = 0.01f;  // baseline lento (remove drift)
const float ALPHA_SMOOTH = 0.20f;  // suavização do sinal AC

// Limiar dinâmico (fração da envoltória de pico)
const float THRESH_FRAC = 0.55f;

// Limites válidos de IBI (ms)
const int MIN_IBI_MS = 300;   // 200 bpm
const int MAX_IBI_MS = 2000;  // 30 bpm

// BPM estável: mediana+ média dos últimos IBIs
const int IBI_HISTORY = 5;
unsigned int ibiBuf[IBI_HISTORY];
int ibiCount = 0;

// Estado do processamento
float baseline   = 0.0f;    // DC (EMA)
float smoothVal  = 0.0f;    // sinal suavizado
float peakEnv    = 50.0f;   // envoltória de pico
bool  aboveThresh = false;
unsigned long lastSampleUs = 0;
unsigned long lastBeatMs   = 0;
int bpm = 0;

static int bpmFromIbi(unsigned int ibiMs) {
  if (ibiCount < IBI_HISTORY) {
    ibiBuf[ibiCount++] = ibiMs;
  } else {
    for (int i = 1; i < IBI_HISTORY; i++) ibiBuf[i-1] = ibiBuf[i];
    ibiBuf[IBI_HISTORY-1] = ibiMs;
  }

  int n = ibiCount;
  if (n == 0) return 0;

  unsigned int tmp[IBI_HISTORY];
  for (int i = 0; i < n; i++) tmp[i] = ibiBuf[i];
  // insertion sort (n pequeno)
  for (int i = 1; i < n; i++) {
    unsigned int key = tmp[i];
    int j = i - 1;
    while (j >= 0 && tmp[j] > key) { tmp[j+1] = tmp[j]; j--; }
    tmp[j+1] = key;
  }
  unsigned int medianIbi = tmp[n/2];

  unsigned long sum = 0;
  for (int i = 0; i < n; i++) sum += ibiBuf[i];
  float meanIbi = (float)sum / n;

  float fusedIbi = 0.5f * medianIbi + 0.5f * meanIbi;
  if (fusedIbi < 1.0f) return 0;
  return (int)(60000.0f / fusedIbi);
}

void setup() {
  Serial.begin(115200);
  pinMode(PULSE_PIN, INPUT);

  // Inicializa baseline com leitura real
  int init = analogRead(PULSE_PIN);
  baseline  = init;
  smoothVal = 0.0f;
  peakEnv   = 50.0f;

  for (int i = 0; i < IBI_HISTORY; i++) ibiBuf[i] = 0;

  Serial.println(F("Monitor de Batimento (PPG) iniciado. Somente BPM."));
}

void loop() {
  const unsigned long nowUs = micros();
  const unsigned long nowMs = millis();

  // ====== Amostragem fixa (250 Hz) ======
  if ((nowUs - lastSampleUs) >= SAMPLE_INTERVAL_US) {
    lastSampleUs += SAMPLE_INTERVAL_US; // evita drift

    int raw = analogRead(PULSE_PIN);             // 0..1023
    baseline += (raw - baseline) * ALPHA_BASE;   // remove DC
    float x = raw - baseline;                    // sinal AC
    smoothVal += (x - smoothVal) * ALPHA_SMOOTH; // suavização

    // Envoltória de picos (sobe rápido, desce devagar)
    if (smoothVal > peakEnv) {
      peakEnv = 0.90f * peakEnv + 0.10f * smoothVal;
    } else {
      peakEnv = 0.995f * peakEnv + 0.005f * smoothVal;
    }

    float thresh = THRESH_FRAC * peakEnv;

    // Cruzamento de limiar (borda de subida) + refratário
    if (!aboveThresh && smoothVal >= thresh) {
      unsigned long ibi = nowMs - lastBeatMs;
      if (lastBeatMs != 0 && ibi >= MIN_IBI_MS && ibi <= MAX_IBI_MS) {
        if (ibi >= REFRACTORY_MS) {
          bpm = bpmFromIbi((unsigned int)ibi);
        }
      }
      lastBeatMs = nowMs;
      aboveThresh = true;
    }
    if (aboveThresh && smoothVal < thresh) {
      aboveThresh = false;
    }

    // (Opcional) DEBUG para o Serial Plotter:
    // Serial.print("ac="); Serial.print((int)x);
    // Serial.print("\tsm="); Serial.print((int)smoothVal);
    // Serial.print("\tpk="); Serial.print((int)peakEnv);
    // Serial.print("\tth="); Serial.println((int)thresh);
  }

  // ====== Saída (a cada ~250 ms) ======
  static unsigned long lastPrintMs = 0;
  if (nowMs - lastPrintMs >= 250) {
    lastPrintMs = nowMs;

    Serial.print(F("BPM: "));
    if (bpm > 0) Serial.print(bpm); else Serial.print(F("--"));
    Serial.println();
  }
}

