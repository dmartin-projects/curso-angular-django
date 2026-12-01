# 86c · Ampliación: el monitor de costes

> **Se lee después del 86b**: usa el tema `gastos-alertas` y `lambda_asume` de `tickets.tf` (86b §4) y añade lo suyo a los archivos del 86. Detrás viene el 89.
>
> **Objetivo:** saber **cada día** cuánto estás gastando en AWS y enterarte **antes** de que sea un problema, aunque la factura diga 0 $ porque la pagan los créditos del plan gratuito. Un presupuesto que mide el gasto **bruto**, avisos por email al 50 %, al 80 % y por previsión, un **freno** que para la máquina si se llega al 100 %, la detección de anomalías por servicio y un resumen cada mañana a las 8:00 con lo gastado por servicio. Todo en Terraform, y las dos Lambdas en Python sin dependencias, con tests.
>
> **Parte 6 · Ampliaciones.** Parte del módulo 86 (AWS), en `code_base/4.proyecto-final-ampliado/`. El código de referencia está en el *commit* «Módulo 86c: el monitor de costes en Terraform…» de ese repo (`git log --oneline --grep "Módulo 86c"` lo encuentra; `git show --stat <commit>` para ver qué añade). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores; el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto.
>
> **Módulos que se aplican:** 68 (el plan gratuito y el presupuesto a mano), 86 (Terraform, roles de IAM, SNS) y 86b (Lambda; de él, solo su §4: el tema `gastos-alertas` y `lambda_asume`, en `tickets.tf`).
>
> **Documentación oficial:** [AWS Budgets](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html) · [Tipos de coste de un presupuesto (créditos, reembolsos)](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-create-filters.html) · [Budgets y SNS](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-sns-policy.html) · [Cost Anomaly Detection](https://docs.aws.amazon.com/cost-management/latest/userguide/manage-ad.html) · [Cost Explorer API](https://docs.aws.amazon.com/aws-cost-management/latest/APIReference/API_GetCostAndUsage.html) · [EventBridge Scheduler y zonas horarias](https://docs.aws.amazon.com/scheduler/latest/UserGuide/schedule-types.html) · [Alarmas de facturación](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/monitor_estimated_charges_with_cloudwatch.html) · [Planes gratuito y de pago](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos.

### El problema, con un ejemplo que ya conoces

En el módulo 68 creaste un presupuesto de 30 $ con `IncludeCredit: false`. ¿Por qué ese detalle? Porque con el plan gratuito **la factura es 0 $ mientras quedan créditos**: AWS cobra cada hora de máquina y la paga con los créditos. Un presupuesto normal mira la factura (lo que pagarías tú), así que **nunca avisa**… hasta el día en que se acaban los créditos. Y ese día, con el plan gratuito, la cuenta **se cierra** (módulo 68, §1).

Con el módulo 86 hay más piezas que gastan: la máquina (si te la dejas encendida), Aurora (si nunca se pausa), las Lambdas, los *logs*. Lo que quieres es lo que haría un equipo con cualquier cuenta de AWS:

1. **Un presupuesto que avise a tiempo**, con el gasto bruto, y por **previsión** (no solo cuando ya te has pasado).
2. **Un freno**: si a pesar de todo se llega al límite, que algo pare lo que más gasta.
3. **Saber qué es raro**: un servicio que de pronto gasta más de lo normal (una *NAT Gateway* creada sin querer, que es la salida a internet de una red privada y cuesta unos 35 $ al mes aunque no pase tráfico; o un bucle de Lambdas).
4. **Verlo cada día**, sin entrar en la consola.

### La idea en una imagen

![Cuatro avisos y un freno: Budgets al 50, 80 % y previsión a un tema; el 100 % a otro tema con el freno; Anomaly Detection por email; un resumen diario a las 8:00; y la alarma de facturación, la red para cuando ya se paga](img/86c-avisos.svg)

- **AWS Budgets**, con `include_credit = false`: avisa al 50 % y al 80 % de lo gastado, y cuando la **previsión** del mes pasa del 99 %. Al 100 %, a otro tema de SNS, el que escucha el freno.
- **El freno** es una Lambda que **para** (no destruye) la máquina con la etiqueta `Name=gastos`. Aurora, sin conexiones, se pausa sola a los 5 minutos.
- **Cost Anomaly Detection** aprende lo normal de cada servicio y avisa de lo que se sale (aquí, con un impacto de 5 $ o más).
- **Un resumen a las 8:00 de Madrid**: lo gastado este mes por servicio, la previsión y lo pagado con créditos, por email.
- **La alarma de facturación** de CloudWatch es la red de seguridad para **después**, cuando ya pagues (créditos agotados o plan de pago): salta cuando la factura estimada del mes (la métrica `EstimatedCharges`) pasa de 30 $. La documentación de CloudWatch no dice cómo cuenta esa métrica los créditos, así que no se cuenta con ella mientras quedan: eso lo hacen el presupuesto y el resumen, que miden el bruto.

Dos expresiones, siempre las mismas: **resta los créditos** (el neto: lo que pagas tú) y **no los resta** (el bruto: lo que consumes).

| Quién mide | ¿Resta los créditos? | Con 25 $ gastados y créditos de sobra, dice… |
|---|---|---|
| Budgets con `include_credit = false` (§1) | No (bruto) | 25 $ |
| El resumen diario, con `SIN_CREDITOS` (§3) | No (bruto) | 25 $ |
| Budgets por defecto (el de una cuenta cualquiera) | Sí (neto) | 0 $ |
| `EstimatedCharges`, la alarma de facturación (§5) | No documentado | No se usa para esto: es la red para cuando ya se paga |

### Pruébalo: el presupuesto que nunca avisa

Un mes de factura simulado: tres horas de práctica al día con la `m7i-flex.large`… y cuatro días con la máquina olvidada encendida. ¿Cuándo avisaría un presupuesto de 30 $ que mide el gasto bruto, y cuándo uno que resta los créditos?

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/86c-presupuesto/`, fuera de Gastos. Crea ahí `presupuesto.py` y ejecútalo con `python3 presupuesto.py` (no necesita nada más; ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```python
# presupuesto.py — un mes de factura con créditos: ¿cuándo avisa un presupuesto de 30 $? (módulo 86c)
PRESUPUESTO = 30.0
CREDITOS = 100.0                       # lo que queda de los del plan gratuito
HORA_EC2, HORA_IP = 0.107, 0.005       # m7i-flex.large e IPv4 pública, en eu-west-1

def gasto_del_dia(dia: int) -> float:
    horas = 24 if 10 <= dia <= 13 else 3   # tres horas de práctica al día… y cuatro días con la máquina olvidada
    return horas * HORA_EC2 + 24 * HORA_IP

bruto = neto = 0.0
creditos, avisos = CREDITOS, {"bruto": [], "neto": []}
for dia in range(1, 31):
    g = gasto_del_dia(dia)
    pagado_con_creditos = min(g, creditos)
    creditos -= pagado_con_creditos
    bruto += g
    neto += g - pagado_con_creditos      # lo que vería un presupuesto que resta los créditos
    prevision = bruto / dia * 30         # la previsión más simple: el ritmo de hasta hoy
    for nombre, valor in (("bruto", bruto), ("neto", neto)):
        for umbral in (50, 80, 100):
            if valor > PRESUPUESTO * umbral / 100 and umbral not in [u for u, _ in avisos[nombre]]:
                avisos[nombre].append((umbral, dia))
    if prevision > PRESUPUESTO and "previsión" not in [u for u, _ in avisos["bruto"]]:
        avisos["bruto"].append(("previsión", dia))
    if dia % 5 == 0 or dia in (10, 13):
        print(f"día {dia:2}: bruto {bruto:6.2f} $  neto {neto:5.2f} $  previsión {prevision:6.2f} $  créditos {creditos:6.2f} $")

print("avisos con el gasto BRUTO (include_credit = false):", avisos["bruto"])
print("avisos con el gasto NETO  (resta los créditos):    ", avisos["neto"] or "ninguno")
```

```text
día  5: bruto   2.21 $  neto  0.00 $  previsión  13.23 $  créditos  97.79 $
día 10: bruto   6.66 $  neto  0.00 $  previsión  19.97 $  créditos  93.34 $
día 13: bruto  14.72 $  neto  0.00 $  previsión  33.97 $  créditos  85.28 $
día 15: bruto  15.60 $  neto  0.00 $  previsión  31.21 $  créditos  84.40 $
día 20: bruto  17.81 $  neto  0.00 $  previsión  26.71 $  créditos  82.19 $
día 25: bruto  20.01 $  neto  0.00 $  previsión  24.02 $  créditos  79.99 $
día 30: bruto  22.22 $  neto  0.00 $  previsión  22.22 $  créditos  77.78 $
avisos con el gasto BRUTO (include_credit = false): [('previsión', 12), (50, 14)]
avisos con el gasto NETO  (resta los créditos):     ninguno
```

Lo que tienes que ver:

- **El neto es 0 todo el mes**: el presupuesto que resta los créditos no avisa nunca, aunque te hayas comido 22 $ de los 100.
- **La previsión avisa el día 12**, en mitad de los días con la máquina olvidada, cuando aún estás a tiempo de apagar. El aviso del 50 % llega el 14, cuando el daño ya está hecho. Por eso los avisos por **previsión** son los útiles; los de "ya has gastado", la confirmación.
- La previsión de AWS es más lista que esta (usa el historial), pero necesita datos: **las primeras semanas de una cuenta no hay previsión** (`DataUnavailableException`). El resumen diario lo dice ("aún sin datos") en vez de fallar.
- **El mes acaba en 22 $**: no llega al 80 % ni al 100 %, así que el freno no salta. Cambia el `13` por `20` (la máquina olvidada una semana más) y verás también el 80 % el día 17 y el 100 % el día 19: ese día pararía la máquina.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `include_credit = false` | El presupuesto **no resta** los créditos: ve el gasto bruto, no la factura | Con créditos, el gasto es 0 y nunca avisa |
| Aviso por previsión | Te enteras **antes** de pasarte | Te enteras cuando ya te has pasado |
| El freno (Lambda + SNS al 100 %) | Para lo que más gasta, aunque no leas el email | Unos días con la máquina encendida y los créditos, a la mitad |
| Política del tema de SNS con `aws:SourceAccount` | Budgets puede publicar, y solo los de **tu** cuenta | Budgets no puede avisar; o, sin la condición, otra cuenta podría usar tu tema (*confused deputy*) |
| Cost Anomaly Detection | Un servicio que se dispara aunque el total aún no llegue al presupuesto | Una NAT Gateway olvidada (≈ 35 $/mes) se descubre al mes siguiente |
| El resumen diario | Ver la tendencia sin entrar en la consola | Solo te enteras cuando salta un aviso |
| EventBridge Scheduler con zona horaria | El resumen a las 8:00 de Madrid todo el año | Un `cron` en UTC cambia de hora en marzo y en octubre |
| La alarma de facturación | La red cuando ya se paga de verdad | Si un día pasas al plan de pago y fallara lo demás, nadie avisa |
| Confirmar las suscripciones de SNS | Que los emails lleguen | Todo configurado y ningún aviso |

### Dónde encaja en Gastos

- **Antes**: el módulo 86 (AWS) y su *topic* de SNS `gastos-alertas` (el de la DLQ del 86b).
- **En la infraestructura**: `infra/terraform/costes.tf` y la variable `presupuesto_mensual` (30 $); las dos Lambdas en `infra/aws/costes/` (`resumen_diario.py` y `apagar.py`) con sus tests en `infra/aws/costes/tests/`; el *provider* `aws.virginia` (la métrica de la factura solo existe en `us-east-1`) y el *provider* `archive` (el zip de las Lambdas) en `versions.tf`; y en `ci.yml`, el paso que ejecuta esos tests.
- **Sustituye** al presupuesto que creaste a mano en el módulo 68 (bórralo para no recibir los avisos dos veces: `aws budgets delete-budget --account-id … --budget-name gastos`).

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Tienes 100 $ de créditos y llevas 25 $ gastados este mes. ¿Qué dice un presupuesto de 30 $ que resta los créditos (el de por defecto)? ¿Y uno con <code>include_credit = false</code>?</summary>

El primero, 0 $ (los créditos lo han pagado todo): ni un aviso. El segundo, 25 $: ya ha avisado al 50 % (15 $) y al 80 % (24 $), y probablemente por previsión antes. Con el plan gratuito, solo el segundo sirve.
</details>

<details>
<summary>2. El freno para la máquina. ¿Qué pasa con los datos? ¿Cómo vuelve todo a funcionar?</summary>

Nada con los datos: están en Aurora (que se pausa sola sin conexiones) y en S3, y el disco de la máquina parada sigue ahí. Para volver: `encendida = false` y `apply` (destruye la máquina parada), y luego `true` y `apply`: la nueva se levanta sola con la última versión (módulo 86, §2.10). O, si es urgente, `aws ec2 start-instances`. Pero antes, mira por qué se llegó al 100 %: ese mes el freno ya no vuelve a saltar (Budgets avisa del 100 % una sola vez por mes), así que, si la enciendes, apágala tú o sube antes `presupuesto_mensual`.
</details>

<details>
<summary>3. ¿Por qué no se vigilan los créditos con la alarma de facturación de CloudWatch?</summary>

Porque `EstimatedCharges` es la factura estimada del mes, y la documentación de CloudWatch no dice cómo cuenta los créditos: no se puede saber si con créditos se queda en unos céntimos o sube con el consumo. Una alarma así no es un aviso en el que apoyarse. Es la red para cuando ya pagas; para ver a qué ritmo se gastan los créditos, Budgets con `include_credit = false` o Cost Explorer filtrando los créditos (como el resumen diario), que miden el bruto.
</details>

> **Ahora sí, el detalle.** El presupuesto y sus temas (§1), las anomalías (§2), el resumen diario (§3), el freno (§4), la alarma de facturación (§5) y cómo activarlo y probarlo con tu cuenta (§6).

---

## 1. El presupuesto y sus temas de SNS

```hcl
# infra/terraform/costes.tf (extracto) — el presupuesto y sus temas de SNS
# infra/terraform/costes.tf — el monitor de costes (módulo 86c)
#
# Con el Free Plan, la factura NETA es 0 mientras quedan créditos: un presupuesto normal (que resta los créditos)
# nunca avisaría. Aquí todo mide el gasto BRUTO, lo que se come los créditos:
#   - AWS Budgets: avisos al 50 % y al 80 % y por previsión; al 100 %, además, para la EC2 (el freno)
#   - Cost Anomaly Detection: un servicio que de pronto gasta más de lo normal (una NAT Gateway olvidada)
#   - una Lambda diaria: lo gastado por servicio y la previsión, por email, a las 8:00 de Madrid
#   - y la alarma de facturación de CloudWatch (us-east-1), sobre la factura estimada (EstimatedCharges): no es el
#     aviso mientras quedan créditos, sino la red para cuando ya se paga (plan de pago, o créditos agotados)

# ── SNS: quién puede publicar en cada tema ──
resource "aws_sns_topic" "presupuesto" {
  name = "gastos-presupuesto-superado" # el 100 %: lo escuchan el email y el freno
}

resource "aws_sns_topic_subscription" "presupuesto_email" {
  topic_arn = aws_sns_topic.presupuesto.arn
  protocol  = "email"
  endpoint  = var.alertas_email
}

# Poner una política a un tema SUSTITUYE la que trae por defecto: hay que nombrar a todos los servicios que publican
# en él. En gastos-alertas, Budgets y las alarmas de CloudWatch (la de la DLQ de los tickets, módulo 86b); en
# gastos-presupuesto-superado, solo Budgets. El resumen diario publica con su rol (misma cuenta): no hace falta aquí.
locals {
  publican_en = {
    alertas     = { arn = aws_sns_topic.alertas.arn, servicios = ["budgets.amazonaws.com", "cloudwatch.amazonaws.com"] }
    presupuesto = { arn = aws_sns_topic.presupuesto.arn, servicios = ["budgets.amazonaws.com"] }
  }
}

data "aws_iam_policy_document" "publican_en" {
  for_each = local.publican_en
  dynamic "statement" {
    for_each = each.value.servicios
    content {
      sid       = replace(split(".", statement.value)[0], "-", "")
      actions   = ["sns:Publish"]
      resources = [each.value.arn]
      principals {
        type        = "Service"
        identifiers = [statement.value]
      }
      condition {
        test     = "StringEquals"
        variable = "aws:SourceAccount" # solo los presupuestos y las alarmas de ESTA cuenta (el "confused deputy")
        values   = [local.cuenta]
      }
    }
  }
}

resource "aws_sns_topic_policy" "publican_en" {
  for_each = local.publican_en
  arn      = each.value.arn
  policy   = data.aws_iam_policy_document.publican_en[each.key].json
}

# ── El presupuesto ──
resource "aws_budgets_budget" "mensual" {
  name         = "gastos-mensual"
  budget_type  = "COST"
  limit_amount = tostring(var.presupuesto_mensual)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  cost_types {
    include_credit = false # LO IMPORTANTE: sin esto, con créditos el gasto es 0 y nunca avisa
    include_refund = false
  }

  dynamic "notification" {
    for_each = { 50 = "ACTUAL", 80 = "ACTUAL", 99 = "FORECASTED" } # 99: la previsión de que se pase
    content {
      comparison_operator       = "GREATER_THAN"
      threshold                 = notification.key
      threshold_type            = "PERCENTAGE"
      notification_type         = notification.value
      subscriber_sns_topic_arns = [aws_sns_topic.alertas.arn]
    }
  }
  notification {
    comparison_operator       = "GREATER_THAN"
    threshold                 = 100
    threshold_type            = "PERCENTAGE"
    notification_type         = "ACTUAL"
    subscriber_sns_topic_arns = [aws_sns_topic.presupuesto.arn] # el email y el freno
  }
  depends_on = [aws_sns_topic_policy.publican_en]
}
```

- **Dos temas**: `gastos-alertas` (el del 86b) para los avisos que solo se leen, y `gastos-presupuesto-superado` para el 100 %, que además de mandar un email **ejecuta** el freno. Separarlos evita que un aviso del 50 % pare la máquina.
- **La política de cada tema** sustituye la que trae por defecto: hay que nombrar a todos los que publican en él. En `gastos-alertas`, Budgets y las alarmas de CloudWatch (la de la DLQ del 86b; sin ella, esa alarma se quedaría muda al aplicar el 86c); en `gastos-presupuesto-superado`, solo Budgets. Un `statement` por servicio (`dynamic "statement"`), y **solo** para los de tu cuenta (`aws:SourceAccount`). Sin la condición, es el problema del ***confused deputy***: otra cuenta podría configurar **su** presupuesto para publicar en **tu** tema, porque el que publica es el servicio de AWS, no la cuenta.
- **`depends_on`**: el presupuesto se crea después de las políticas. Si no, AWS comprueba al crearlo que puede publicar en el tema, y falla.
- **99 % por previsión**, no 100 %: la previsión rara vez cae exacta, y un poco antes es mejor.
- **De otros archivos**: el tema `alertas` (`gastos-alertas`) se crea en `tickets.tf` (86b §4); `local.cuenta` (el número de la cuenta, de `aws_caller_identity`), en `locals.tf`.

Lo que `costes.tf` añade a los archivos del 86: la variable del presupuesto (y la de los avisos, que el 86b creó, dice ahora que también es para esto), el *provider* `archive` para el zip de las Lambdas (§4) y un segundo *provider* de AWS en `us-east-1` para la alarma de facturación (§5):

```diff
diff --git a/infra/terraform/variables.tf b/infra/terraform/variables.tf
--- a/infra/terraform/variables.tf
+++ b/infra/terraform/variables.tf
@@ -29,9 +29,14 @@ variable "lambda_imagen_tag" {
   default     = ""
   description = "La etiqueta de la imagen de la Lambda en ECR (sha-1a2b3c4). Vacía: sin Lambdas (la primera imagen la sube el CI)"
 }
+variable "presupuesto_mensual" {
+  type        = number
+  default     = 30
+  description = "Dólares al mes de gasto BRUTO (antes de créditos). Al 50/80 % avisa; al 100 %, avisa y para la EC2"
+}
 variable "alertas_email" {
   type        = string
-  description = "Dónde avisan las alarmas (la DLQ de los tickets). Hay que confirmar la suscripción"
+  description = "Dónde avisan las alarmas (la DLQ de los tickets) y el monitor de costes. Hay que confirmar la suscripción"
 }
 
 # ── Nombres ──
```

```diff
diff --git a/infra/terraform/versions.tf b/infra/terraform/versions.tf
--- a/infra/terraform/versions.tf
+++ b/infra/terraform/versions.tf
@@ -4,6 +4,7 @@ terraform {
 
   required_providers {
     aws       = { source = "hashicorp/aws", version = "~> 6.73" }
+    archive   = { source = "hashicorp/archive", version = "~> 2.7" } # módulo 86c: el zip de las Lambdas de costes
     vercel    = { source = "vercel/vercel", version = "~> 5.24" }
     hostinger = { source = "hostinger/hostinger", version = "~> 0.1.7" } # 0.x: versión fija, revisa antes de subir
   }
@@ -21,7 +22,16 @@ terraform {
 provider "aws" {
   region = var.region # las credenciales: las de tu usuario (aws configure sso) o, en GitHub, las del rol OIDC
   default_tags {
-    tags = { proyecto = "gastos", gestionado = "terraform" } # para filtrar en la factura
+    tags = { proyecto = "gastos", gestionado = "terraform" } # para filtrar en la factura y en el monitor de costes
+  }
+}
+
+# Módulo 86c: la métrica de la factura (EstimatedCharges) solo existe en us-east-1
+provider "aws" {
+  alias  = "virginia"
+  region = "us-east-1"
+  default_tags {
+    tags = { proyecto = "gastos", gestionado = "terraform" }
   }
 }
 
```

## 2. Las anomalías

```hcl
# infra/terraform/costes.tf (extracto) — las anomalías
# ── Anomalías: un gasto raro por servicio, aunque no llegue al presupuesto ──
resource "aws_ce_anomaly_monitor" "servicios" {
  name              = "gastos-servicios"
  monitor_type      = "DIMENSIONAL"
  monitor_dimension = "SERVICE"
}

resource "aws_ce_anomaly_subscription" "email" {
  name             = "gastos-anomalias"
  frequency        = "DAILY"
  monitor_arn_list = [aws_ce_anomaly_monitor.servicios.arn]
  subscriber {
    type    = "EMAIL"
    address = var.alertas_email
  }
  threshold_expression {
    dimension {
      key           = "ANOMALY_TOTAL_IMPACT_ABSOLUTE"
      match_options = ["GREATER_THAN_OR_EQUAL"]
      values        = ["5"] # dólares: menos que eso es ruido
    }
  }
}
```

- **`DIMENSIONAL` por `SERVICE`**: un modelo por servicio. Aprende lo que gasta cada uno de normal (necesita unos días de historial) y marca lo que se sale.
- **5 $ de impacto total**: por debajo, el ruido de una cuenta pequeña (un día con más *logs*) llenaría el correo.
- **El email lo manda Cost Anomaly Detection directamente** (`subscriber` de tipo `EMAIL`), en un resumen diario: sin SNS ni suscripción que confirmar.

## 3. El resumen diario

```python
# infra/aws/costes/resumen_diario.py — una Lambda que cada mañana manda lo gastado en AWS (módulo 86c)
"""Lo gastado este mes hasta ayer, por servicio, y la previsión hasta fin de mes, por email (SNS). El día 1, el mes
que acaba de cerrar, sin previsión (la que hay es la del mes nuevo: sumarla mezclaría dos meses).

SIN los créditos: con el Free Plan, la factura neta es 0 mientras quedan créditos, y lo que interesa es a qué ritmo
se gastan. Cost Explorer cobra 0,01 $ por petición: tres al día, unos 0,90 $ al mes. Sin dependencias: el runtime
de Lambda trae boto3."""

import os
from datetime import UTC, date, datetime, timedelta

import boto3

SIN_CREDITOS = {"Not": {"Dimensions": {"Key": "RECORD_TYPE", "Values": ["Credit", "Refund"]}}}
SOLO_CREDITOS = {"Dimensions": {"Key": "RECORD_TYPE", "Values": ["Credit"]}}
MESES = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()


def periodo(hoy: date) -> tuple[str, str]:
    """Del día 1 hasta hoy (Cost Explorer no incluye el último día). El día 1, el mes anterior entero."""
    inicio = hoy.replace(day=1)
    if inicio == hoy:
        inicio = (hoy - timedelta(days=1)).replace(day=1)
    return inicio.isoformat(), hoy.isoformat()


def _siguiente_mes(d: date) -> date:
    return (d.replace(day=28) + timedelta(days=4)).replace(day=1)


def resumen(
    grupos: list[tuple[str, float]], prevision: float | None, creditos: float, inicio: str, *, cerrado: bool = False
) -> str:
    total = sum(c for _, c in grupos)
    mes = MESES[int(inicio[5:7]) - 1]
    if cerrado:
        lineas = [f"Gastos en AWS, {mes} (mes cerrado): {total:.2f} $ (sin créditos)."]
    else:
        lineas = [f"Gastos en AWS, {mes} hasta ayer: {total:.2f} $ (sin créditos)."]
        lineas.append(
            f"Previsión a fin de mes: {prevision:.2f} $." if prevision is not None else "Previsión: aún sin datos."
        )
    if creditos:
        lineas.append(f"Pagado con créditos: {abs(creditos):.2f} $.")
    lineas.append("")
    for servicio, coste in sorted(grupos, key=lambda g: -g[1])[:8]:
        if coste >= 0.01:
            lineas.append(f"  {coste:7.2f} $  {servicio}")
    return "\n".join(lineas)


def manejar(evento, contexto=None, *, ce=None, sns=None, hoy: date | None = None) -> str:
    ce = ce or boto3.client("ce", region_name="us-east-1")  # Cost Explorer solo tiene endpoint en us-east-1
    sns = sns or boto3.client("sns")
    hoy = hoy or datetime.now(UTC).date()
    inicio, fin = periodo(hoy)

    r = ce.get_cost_and_usage(
        TimePeriod={"Start": inicio, "End": fin},
        Granularity="MONTHLY",
        Metrics=["UnblendedCost"],
        Filter=SIN_CREDITOS,
        GroupBy=[{"Type": "DIMENSION", "Key": "SERVICE"}],
    )
    grupos = [
        (g["Keys"][0], float(g["Metrics"]["UnblendedCost"]["Amount"]))
        for periodo_ in r["ResultsByTime"]
        for g in periodo_["Groups"]
    ]
    c = ce.get_cost_and_usage(
        TimePeriod={"Start": inicio, "End": fin}, Granularity="MONTHLY", Metrics=["UnblendedCost"], Filter=SOLO_CREDITOS
    )
    creditos = sum(float(p["Total"]["UnblendedCost"]["Amount"]) for p in c["ResultsByTime"])
    cerrado = hoy.day == 1  # el periodo es el mes anterior entero (periodo())
    prevision = None if cerrado else _prevision(ce, hoy, sum(c for _, c in grupos))

    texto = resumen(grupos, prevision, creditos, inicio, cerrado=cerrado)
    total = sum(c for _, c in grupos)
    sns.publish(TopicArn=os.environ["TEMA_ARN"], Subject=f"Gastos en AWS: {total:.2f} $", Message=texto)
    return texto


def _prevision(ce, hoy: date, gastado: float) -> float | None:
    """Lo gastado hasta ayer más lo que Cost Explorer prevé de hoy a fin de mes (None sin historial)."""
    try:
        f = ce.get_cost_forecast(
            TimePeriod={"Start": hoy.isoformat(), "End": _siguiente_mes(hoy).isoformat()},
            Metric="UNBLENDED_COST",
            Granularity="MONTHLY",
            Filter=SIN_CREDITOS,
        )
        return gastado + float(f["Total"]["Amount"])
    except ce.exceptions.DataUnavailableException:  # las primeras semanas de una cuenta: no hay con qué prever
        return None
```

- **Sin créditos ni reembolsos** (`SIN_CREDITOS`: un filtro `Not` sobre `RECORD_TYPE`): el gasto bruto, por servicio. Y aparte, lo pagado con créditos, para ver a qué ritmo se van.
- **El periodo**: del día 1 a hoy (Cost Explorer no incluye el último día), así que el email dice «hasta ayer». El día 1 de cada mes, el mes anterior entero, «(mes cerrado)», y **sin previsión**: la que daría Cost Explorer ese día es la del mes nuevo, y sumarla mezclaría dos meses (lo comprueba `test_el_dia_1_el_mes_cerrado_sin_sumarle_la_prevision_del_nuevo`).
- **La previsión** (`_prevision`), de hoy a fin de mes, más lo gastado. Con una cuenta nueva no hay datos (`DataUnavailableException`): el resumen lo dice y sigue.
- **Cost Explorer solo tiene *endpoint* en `us-east-1`**, aunque todo lo demás esté en Irlanda. Y cobra **0,01 $ por petición**: tres al día, unos 0,90 $ al mes. Es lo único del monitor que cuesta algo.
- **Sin dependencias**: el *runtime* de Python de Lambda trae boto3. El código se sube en un zip que Terraform genera (`archive_file`), sin imagen ni ECR.
- **Los clientes se inyectan** (`ce=None, sns=None, hoy=None`): en producción, los de boto3; en los tests, clientes con `Stubber`, que responden lo que el test les dice y comprueban que se les pidió lo correcto.

Los tests del resumen (los del freno, en el §4, con el freno):

```python
# infra/aws/costes/tests/test_costes.py (extracto) — el resumen diario
"""Las dos Lambdas del monitor de costes (módulo 86c), con los clientes de AWS de mentira (botocore Stubber)."""

import os
import sys
from datetime import date
from pathlib import Path

import boto3
import pytest
from botocore.stub import ANY, Stubber

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import apagar  # noqa: E402
import resumen_diario  # noqa: E402

os.environ.setdefault("AWS_DEFAULT_REGION", "eu-west-1")


def _coste(importe):
    return {"UnblendedCost": {"Amount": str(importe), "Unit": "USD"}}


@pytest.mark.parametrize(
    ("hoy", "esperado"),
    [(date(2026, 11, 15), ("2026-11-01", "2026-11-15")), (date(2026, 12, 1), ("2026-11-01", "2026-12-01"))],
)
def test_del_dia_1_a_hoy_y_el_dia_1_el_mes_anterior(hoy, esperado):
    assert resumen_diario.periodo(hoy) == esperado


def test_el_resumen_sin_creditos_por_servicio_y_con_prevision(monkeypatch):
    monkeypatch.setenv("TEMA_ARN", "arn:aws:sns:eu-west-1:123456789012:gastos-alertas")
    ce, sns = boto3.client("ce", region_name="us-east-1"), boto3.client("sns", region_name="eu-west-1")
    with Stubber(ce) as s_ce, Stubber(sns) as s_sns:
        s_ce.add_response(
            "get_cost_and_usage",
            {
                "ResultsByTime": [
                    {
                        "Groups": [
                            {"Keys": ["Amazon Elastic Compute Cloud - Compute"], "Metrics": _coste(6.5)},
                            {"Keys": ["Amazon Relational Database Service"], "Metrics": _coste(3.25)},
                            {"Keys": ["AWS Lambda"], "Metrics": _coste(0.001)},
                        ]
                    }
                ]
            },  # fmt: skip
            {
                "TimePeriod": {"Start": "2026-11-01", "End": "2026-11-15"},
                "Granularity": "MONTHLY",
                "Metrics": ["UnblendedCost"],
                "Filter": resumen_diario.SIN_CREDITOS,
                "GroupBy": ANY,
            },  # fmt: skip
        )
        s_ce.add_response("get_cost_and_usage", {"ResultsByTime": [{"Total": _coste(-9.75)}]}, None)
        s_ce.add_response("get_cost_forecast", {"Total": {"Amount": "11.0", "Unit": "USD"}}, None)
        s_sns.add_response(
            "publish", {"MessageId": "1"}, {"TopicArn": ANY, "Subject": "Gastos en AWS: 9.75 $", "Message": ANY}
        )

        texto = resumen_diario.manejar({}, ce=ce, sns=sns, hoy=date(2026, 11, 15))

    assert texto.splitlines()[:3] == [
        "Gastos en AWS, noviembre hasta ayer: 9.75 $ (sin créditos).",
        "Previsión a fin de mes: 20.75 $.",
        "Pagado con créditos: 9.75 $.",
    ]
    assert "Compute" in texto.splitlines()[4] and "Lambda" not in texto  # de mayor a menor, sin los céntimos sueltos


def test_el_dia_1_el_mes_cerrado_sin_sumarle_la_prevision_del_nuevo(monkeypatch):
    monkeypatch.setenv("TEMA_ARN", "arn:aws:sns:eu-west-1:123456789012:gastos-alertas")
    ce, sns = boto3.client("ce", region_name="us-east-1"), boto3.client("sns", region_name="eu-west-1")
    with Stubber(ce) as s_ce, Stubber(sns) as s_sns:
        s_ce.add_response(
            "get_cost_and_usage",
            {
                "ResultsByTime": [
                    {"Groups": [{"Keys": ["Amazon Elastic Compute Cloud - Compute"], "Metrics": _coste(22)}]}
                ]
            },
            {
                "TimePeriod": {"Start": "2026-11-01", "End": "2026-12-01"},
                "Granularity": "MONTHLY",
                "Metrics": ["UnblendedCost"],
                "Filter": resumen_diario.SIN_CREDITOS,
                "GroupBy": ANY,
            },  # fmt: skip
        )
        s_ce.add_response("get_cost_and_usage", {"ResultsByTime": [{"Total": _coste(-22)}]}, None)
        # Sin get_cost_forecast: la de diciembre no es la de noviembre (si se llamara, Stubber fallaría)
        s_sns.add_response(
            "publish", {"MessageId": "1"}, {"TopicArn": ANY, "Subject": "Gastos en AWS: 22.00 $", "Message": ANY}
        )
        texto = resumen_diario.manejar({}, ce=ce, sns=sns, hoy=date(2026, 12, 1))

    assert texto.splitlines()[:2] == [
        "Gastos en AWS, noviembre (mes cerrado): 22.00 $ (sin créditos).",
        "Pagado con créditos: 22.00 $.",
    ]
    assert "Previsión" not in texto


def test_una_cuenta_nueva_sin_datos_para_prever(monkeypatch):
    monkeypatch.setenv("TEMA_ARN", "arn:aws:sns:eu-west-1:123456789012:gastos-alertas")
    ce, sns = boto3.client("ce", region_name="us-east-1"), boto3.client("sns", region_name="eu-west-1")
    with Stubber(ce) as s_ce, Stubber(sns) as s_sns:
        s_ce.add_response("get_cost_and_usage", {"ResultsByTime": [{"Groups": []}]}, None)
        s_ce.add_response("get_cost_and_usage", {"ResultsByTime": [{"Total": _coste(0)}]}, None)
        s_ce.add_client_error("get_cost_forecast", "DataUnavailableException")
        s_sns.add_response("publish", {"MessageId": "1"}, None)
        texto = resumen_diario.manejar({}, ce=ce, sns=sns, hoy=date(2026, 11, 3))
    assert "Previsión: aún sin datos." in texto
```

🔎 **Contraprueba**: quitando el filtro `SIN_CREDITOS` de la primera consulta, el *stub* falla porque la petición no es la esperada; y en `terraform test`, con `include_credit = true`, falla el `assert` "El presupuesto mide el gasto BRUTO" (§6).

En el CI, un paso del *job* `infra` de `ci.yml` ejecuta estos tests sin cuenta:

```diff
diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml
--- a/.github/workflows/ci.yml
+++ b/.github/workflows/ci.yml
@@ -210,6 +210,10 @@ jobs:
           terraform test
       - name: Scripts
         run: shellcheck infra/*.sh infra/aws/*.sh
+      - name: Las Lambdas del monitor de costes (módulo 86c), con los clientes de AWS de mentira
+        run: |
+          pip install --quiet boto3 pytest
+          python -m pytest -q infra/aws/costes/tests
       - name: Los secretos están cifrados
         run: |
           curl -fsSLo /usr/local/bin/sops https://github.com/getsops/sops/releases/download/v3.13.3/sops-v3.13.3.linux.amd64
```

## 4. El freno

```python
# infra/aws/costes/apagar.py — el freno de emergencia: el presupuesto llega al 100 % y la EC2 se para (módulo 86c)
"""La llama SNS cuando AWS Budgets avisa de que se ha superado el presupuesto del mes. Para (stop, no destruye) la
máquina de Gastos: el disco y la IP se quedan, y Aurora, sin conexiones, se pausa sola a los 5 minutos.

Para volver: terraform apply con encendida = false y luego true (Terraform no arranca una máquina parada)."""

import boto3


def manejar(evento, contexto=None, *, ec2=None) -> list[str]:
    ec2 = ec2 or boto3.client("ec2")
    r = ec2.describe_instances(
        Filters=[
            {"Name": "tag:Name", "Values": ["gastos"]},
            {"Name": "instance-state-name", "Values": ["pending", "running"]},
        ]
    )
    ids = [i["InstanceId"] for res in r["Reservations"] for i in res["Instances"]]
    if ids:
        ec2.stop_instances(InstanceIds=ids)
    print(f"Presupuesto superado: paradas {ids or 'ninguna (ya estaba apagada)'}")
    return ids
```

Sus dos tests, en el mismo archivo que los del resumen:

```python
# infra/aws/costes/tests/test_costes.py (extracto) — el freno
def test_el_freno_para_la_maquina_de_gastos_y_solo_esa():
    ec2 = boto3.client("ec2", region_name="eu-west-1")
    with Stubber(ec2) as s:
        s.add_response(
            "describe_instances",
            {"Reservations": [{"Instances": [{"InstanceId": "i-0abc"}]}]},
            {
                "Filters": [
                    {"Name": "tag:Name", "Values": ["gastos"]},
                    {"Name": "instance-state-name", "Values": ["pending", "running"]},
                ]
            },  # fmt: skip
        )
        s.add_response("stop_instances", {"StoppingInstances": []}, {"InstanceIds": ["i-0abc"]})
        assert apagar.manejar({}, ec2=ec2) == ["i-0abc"]


def test_el_freno_con_la_maquina_ya_apagada_no_hace_nada():
    ec2 = boto3.client("ec2", region_name="eu-west-1")
    with Stubber(ec2) as s:
        s.add_response("describe_instances", {"Reservations": []}, None)
        assert apagar.manejar({}, ec2=ec2) == []  # y sin llamar a stop_instances: Stubber fallaría
```

```text
$ python -m pytest -q infra/aws/costes/tests
.......                                                                  [100%]
7 passed
```

```hcl
# infra/terraform/costes.tf (extracto) — las dos Lambdas, su horario y el freno
# ── Las dos Lambdas (Python sin dependencias: el runtime trae boto3) ──
data "archive_file" "costes" {
  type        = "zip"
  source_dir  = "${path.module}/../aws/costes"
  excludes    = ["tests", "tests/test_costes.py", "__pycache__"]
  output_path = "${path.module}/.terraform/costes.zip"
}

locals {
  lambdas_costes = {
    resumen = { handler = "resumen_diario.manejar", segundos = 30 }
    freno   = { handler = "apagar.manejar", segundos = 30 }
  }
}

resource "aws_cloudwatch_log_group" "costes" {
  for_each          = local.lambdas_costes
  name              = "/aws/lambda/gastos-costes-${each.key}"
  retention_in_days = 30
}

resource "aws_iam_role" "costes" {
  for_each           = local.lambdas_costes
  name               = "gastos-costes-${each.key}"
  assume_role_policy = data.aws_iam_policy_document.lambda_asume.json
}

data "aws_iam_policy_document" "costes" {
  for_each = local.lambdas_costes
  statement {
    sid       = "SusLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.costes[each.key].arn}:*"]
  }
  dynamic "statement" {
    for_each = each.key == "resumen" ? [1] : []
    content {
      sid       = "LeerLaFactura" # Cost Explorer no admite permisos por recurso: "*" o nada
      actions   = ["ce:GetCostAndUsage", "ce:GetCostForecast"]
      resources = ["*"]
    }
  }
  dynamic "statement" {
    for_each = each.key == "resumen" ? [1] : []
    content {
      sid       = "AvisarPorEmail"
      actions   = ["sns:Publish"]
      resources = [aws_sns_topic.alertas.arn]
    }
  }
  dynamic "statement" {
    for_each = each.key == "freno" ? [1] : []
    content {
      sid       = "VerLasMaquinas" # DescribeInstances tampoco admite permisos por recurso
      actions   = ["ec2:DescribeInstances"]
      resources = ["*"]
    }
  }
  dynamic "statement" {
    for_each = each.key == "freno" ? [1] : []
    content {
      sid       = "PararSoloLaDeGastos"
      actions   = ["ec2:StopInstances"]
      resources = ["arn:aws:ec2:${var.region}:${local.cuenta}:instance/*"]
      condition {
        test     = "StringEquals"
        variable = "aws:ResourceTag/Name"
        values   = ["gastos"]
      }
    }
  }
}

resource "aws_iam_role_policy" "costes" {
  for_each = local.lambdas_costes
  name     = "gastos-costes-${each.key}"
  role     = aws_iam_role.costes[each.key].id
  policy   = data.aws_iam_policy_document.costes[each.key].json
}

resource "aws_lambda_function" "costes" {
  for_each         = local.lambdas_costes
  function_name    = "gastos-costes-${each.key}"
  role             = aws_iam_role.costes[each.key].arn
  runtime          = "python3.13"
  handler          = each.value.handler
  filename         = data.archive_file.costes.output_path
  source_code_hash = data.archive_file.costes.output_base64sha256
  timeout          = each.value.segundos
  memory_size      = 128
  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.costes[each.key].name
  }
  environment {
    variables = { TEMA_ARN = aws_sns_topic.alertas.arn }
  }
}

# El resumen, cada mañana a las 8:00 de Madrid (EventBridge Scheduler entiende zonas horarias: un cron en UTC
# cambiaría de hora dos veces al año)
data "aws_iam_policy_document" "scheduler_asume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "scheduler" {
  name               = "gastos-costes-scheduler"
  assume_role_policy = data.aws_iam_policy_document.scheduler_asume.json
}

data "aws_iam_policy_document" "scheduler" {
  statement {
    actions   = ["lambda:InvokeFunction"]
    resources = [aws_lambda_function.costes["resumen"].arn]
  }
}

resource "aws_iam_role_policy" "scheduler" {
  name   = "gastos-costes-scheduler"
  role   = aws_iam_role.scheduler.id
  policy = data.aws_iam_policy_document.scheduler.json
}

resource "aws_scheduler_schedule" "resumen" {
  name                         = "gastos-costes-resumen"
  schedule_expression          = "cron(0 8 * * ? *)"
  schedule_expression_timezone = "Europe/Madrid"
  flexible_time_window {
    mode = "OFF"
  }
  target {
    arn      = aws_lambda_function.costes["resumen"].arn
    role_arn = aws_iam_role.scheduler.arn
  }
}

# El freno escucha el tema del 100 %
resource "aws_sns_topic_subscription" "freno" {
  topic_arn = aws_sns_topic.presupuesto.arn
  protocol  = "lambda"
  endpoint  = aws_lambda_function.costes["freno"].arn
}

resource "aws_lambda_permission" "freno" {
  statement_id  = "DesdeElPresupuesto"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.costes["freno"].function_name
  principal     = "sns.amazonaws.com"
  source_arn    = aws_sns_topic.presupuesto.arn
}
```

- **`stop`, no `terminate`**: parar es reversible y no toca nada. Destruir la máquina es cosa de Terraform (`encendida = false`), que es quien la creó.
- **Para volver, dos `apply`** (`encendida = false` y luego `true`): para Terraform, la máquina parada sigue **existiendo**. `count = var.encendida ? 1 : 0` solo decide si existe, y `aws_instance` no gestiona si está encendida o parada, así que un `apply` con `true` no ve nada que cambiar. Destruirla y crearla da una máquina nueva que arranca sola con la última versión.
- **Salta una vez por mes**: Budgets manda cada aviso de gasto real una sola vez por presupuesto y periodo. Si enciendes la máquina después de que salte, ese mes ya no hay freno: sube antes `presupuesto_mensual` a sabiendas, o apágala tú.
- **No es inmediato**: Budgets trabaja con los datos de facturación, que AWS actualiza al menos una vez al día. Entre pasar del 100 % y la parada pueden pasar horas: el freno acota el daño, no lo deja en 30 $ exactos.
- **`lambda_asume`** (que Lambda pueda asumir el rol) es el de `tickets.tf` (86b §4): el mismo para las tres funciones.
- **El rol del freno** solo puede ver máquinas (`DescribeInstances` no admite permisos por recurso) y **parar la que tenga la etiqueta `Name=gastos`** (`aws:ResourceTag/Name`). Aunque alguien cambiara el código, no podría parar otra máquina de la cuenta.
- **¿Por qué una Lambda y no una *budget action*?** AWS Budgets puede parar instancias por su cuenta (una acción `STOP_EC2_INSTANCES`), pero con una **lista fija de IDs**. Aquí la máquina se destruye y se crea con cada `encendida` (módulo 86, §2.10): su ID cambia cada vez. La Lambda la busca por etiqueta (ejercicio 2).
- **EventBridge Scheduler con `Europe/Madrid`**: las reglas clásicas de EventBridge solo entienden UTC, y el resumen llegaría a las 9:00 o a las 10:00 según la época del año.

## 5. La alarma de facturación

```hcl
# infra/terraform/costes.tf (extracto) — la alarma de facturación
# ── La red de seguridad: la alarma de facturación (necesita "Receive CloudWatch billing alerts" en las
#    preferencias de Billing, una vez, a mano). Solo en us-east-1, con su propio tema. EstimatedCharges es la
#    factura estimada del mes; la documentación de CloudWatch no dice cómo cuenta los créditos, así que no se
#    cuenta con ella para avisar mientras quedan: eso lo hacen el presupuesto y el resumen, que miden el bruto ──
resource "aws_sns_topic" "facturacion" {
  provider = aws.virginia
  name     = "gastos-facturacion"
}

resource "aws_sns_topic_subscription" "facturacion" {
  provider  = aws.virginia
  topic_arn = aws_sns_topic.facturacion.arn
  protocol  = "email"
  endpoint  = var.alertas_email
}

resource "aws_cloudwatch_metric_alarm" "facturacion" {
  provider            = aws.virginia
  alarm_name          = "gastos-facturacion"
  alarm_description   = "La factura estimada del mes pasa del presupuesto (${var.presupuesto_mensual} $)"
  namespace           = "AWS/Billing"
  metric_name         = "EstimatedCharges"
  dimensions          = { Currency = "USD" }
  statistic           = "Maximum"
  period              = 21600 # se actualiza unas veces al día: cada 6 h basta
  evaluation_periods  = 1
  threshold           = var.presupuesto_mensual
  comparison_operator = "GreaterThanThreshold"
  alarm_actions       = [aws_sns_topic.facturacion.arn]
}
```

- **Solo en `us-east-1`**: la métrica `AWS/Billing EstimatedCharges` se publica ahí para toda la cuenta. Por eso el *provider* con alias `aws.virginia` y un tema de SNS propio en esa región (una alarma solo publica en temas de su región).
- **Hay que activarla a mano una vez**: *Billing → Billing preferences → Receive CloudWatch billing alerts*. Sin eso, la métrica no existe y la alarma se queda en `INSUFFICIENT_DATA`.
- **No vigila los créditos**: `EstimatedCharges` es la factura estimada, y la documentación de CloudWatch no dice cómo cuenta los créditos. Es la red para cuando ya pagues. Mientras tanto, la vigilancia de verdad son el presupuesto y el resumen.

## 6. Activarlo y probarlo con tu cuenta

1. **Cost Explorer**: la primera vez hay que abrirlo en la consola (*Billing and Cost Management → Cost Explorer*) para que AWS lo active; los datos tardan hasta 24 horas en aparecer, y la API no responde antes.
2. ***Receive CloudWatch billing alerts***, en las preferencias de Billing (§5).
3. `terraform apply` (con el resto del módulo 86). Tienes que ver `will be created` para el presupuesto, los temas, las Lambdas, el horario y las alarmas.
4. **Confirma los emails**: llegan dos de *AWS Notifications* (`gastos-presupuesto-superado` y `gastos-facturacion`), además del de `gastos-alertas` del 86b. *Confirm subscription* en cada uno.
5. **El resumen, ya**: `aws lambda invoke --function-name gastos-costes-resumen /dev/stdout`. Tienes que ver el texto y, en tu correo, el mismo resumen con el asunto `Gastos en AWS: X $`.
6. **El freno, a propósito** (con la máquina encendida y sabiendo que la vas a parar): `aws sns publish --topic-arn <arn de gastos-presupuesto-superado> --message prueba`. Tienes que ver la máquina en `stopping` (`aws ec2 describe-instances --filters Name=tag:Name,Values=gastos --query 'Reservations[].Instances[].State.Name'`) y, en `/aws/lambda/gastos-costes-freno`, `Presupuesto superado: paradas ['i-…']`. Vuelve con `encendida = false`, `apply`, `true`, `apply`.
7. **Borra el presupuesto del módulo 68** (§0, *Dónde encaja*).

La configuración, sin cuenta: el *run* `costes` de `terraform test` (los demás *runs*, en los módulos 86 y 86b), con los *mocks* de lo que necesita:

```diff
diff --git a/infra/terraform/tests/plan.tftest.hcl b/infra/terraform/tests/plan.tftest.hcl
--- a/infra/terraform/tests/plan.tftest.hcl
+++ b/infra/terraform/tests/plan.tftest.hcl
@@ -28,6 +28,9 @@ mock_provider "aws" {
   mock_resource "aws_ecr_repository" {
     defaults = { arn = "arn:aws:ecr:eu-west-1:123456789012:repository/gastos-lambda-tickets", repository_url = "123456789012.dkr.ecr.eu-west-1.amazonaws.com/gastos-lambda-tickets" }
   }
+  mock_resource "aws_ce_anomaly_monitor" {
+    defaults = { arn = "arn:aws:ce::123456789012:anomalymonitor/gastos" }
+  }
   mock_data "aws_iam_policy_document" { # el simulado inventaría el JSON; los roles exigen uno válido
     defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
   }
@@ -53,6 +56,13 @@ mock_provider "aws" {
   }
 }
 
+mock_provider "aws" {
+  alias = "virginia" # la alarma de facturación (us-east-1)
+  mock_resource "aws_sns_topic" {
+    defaults = { arn = "arn:aws:sns:us-east-1:123456789012:gastos-facturacion" }
+  }
+}
+
 mock_provider "vercel" {
   override_data {
     target = data.vercel_domain_config.produccion
@@ -171,6 +181,45 @@ run "permisos" {
   }
 }
 
+run "costes" {
+  command = apply
+  assert {
+    condition     = one(aws_budgets_budget.mensual.cost_types).include_credit == false
+    error_message = "El presupuesto mide el gasto BRUTO: con créditos, el neto es 0 y nunca avisaría"
+  }
+  assert {
+    condition     = length(aws_budgets_budget.mensual.notification) == 4
+    error_message = "Avisos al 50 % y al 80 %, por previsión, y el 100 %"
+  }
+  assert {
+    condition     = anytrue([for n in aws_budgets_budget.mensual.notification : n.threshold == 100 && n.notification_type == "ACTUAL" && contains(n.subscriber_sns_topic_arns, aws_sns_topic.presupuesto.arn)])
+    error_message = "Al 100 %, el tema que escucha el freno"
+  }
+  assert {
+    condition     = aws_sns_topic_subscription.freno.protocol == "lambda" && aws_sns_topic_subscription.freno.topic_arn == aws_sns_topic.presupuesto.arn
+    error_message = "El freno (la Lambda que para la EC2) escucha el 100 %"
+  }
+  assert {
+    condition     = aws_scheduler_schedule.resumen.schedule_expression_timezone == "Europe/Madrid"
+    error_message = "El resumen, a las 8:00 de Madrid todo el año (no en UTC)"
+  }
+  assert {
+    condition = alltrue([for s in data.aws_iam_policy_document.costes["freno"].statement :
+    s.sid != "PararSoloLaDeGastos" || anytrue([for c in s.condition : c.variable == "aws:ResourceTag/Name" && contains(c.values, "gastos")])])
+    error_message = "El freno solo puede parar la máquina con la etiqueta Name=gastos"
+  }
+  assert {
+    condition     = aws_cloudwatch_metric_alarm.facturacion.namespace == "AWS/Billing" && aws_cloudwatch_metric_alarm.facturacion.threshold == 30
+    error_message = "La alarma de facturación, al presupuesto"
+  }
+  assert {
+    condition = alltrue([for servicio in ["budgets.amazonaws.com", "cloudwatch.amazonaws.com"] :
+      anytrue([for s in data.aws_iam_policy_document.publican_en["alertas"].statement :
+    anytrue([for p in s.principals : contains(p.identifiers, servicio)])])])
+    error_message = "En gastos-alertas publican Budgets y la alarma de la DLQ (CloudWatch): la política sustituye a la de por defecto"
+  }
+}
+
 run "dns_y_vercel" {
   command = apply # con providers simulados: no toca nada real
 
```

🔎 **Comprobado sin cuenta**: las dos Lambdas con `Stubber` (7 tests, en el CI) y la configuración con `terraform test` (el *run* `costes`, arriba: gasto bruto, los cuatro avisos, el freno en el tema del 100 %, el horario en Madrid, el freno limitado a la etiqueta, la alarma al presupuesto y quién puede publicar en `gastos-alertas`). **Con tu cuenta**: los pasos 5 y 6.

---

## ❌ Errores típicos

- **Un presupuesto que resta los créditos** (el de por defecto) en una cuenta con créditos: no avisa nunca.
- **Solo avisos de "ya has gastado"**: llegan tarde. El útil es el de previsión.
- **No confirmar las suscripciones de SNS**: todo bien configurado y ni un email.
- **La política del tema sin `aws:SourceAccount`**: el *confused deputy*.
- **Un freno que destruye** (o que puede parar cualquier máquina de la cuenta): el freno tiene que ser reversible y acotado.
- **Fiarse de la alarma de facturación con créditos**: no está documentado cómo cuenta los créditos; mientras quedan, avisan el presupuesto y el resumen.
- **El resumen con un `cron` en UTC**: una hora más tarde medio año.
- **Llamar a Cost Explorer cada pocos minutos**: 0,01 $ por petición; una vez al día basta (los datos se actualizan unas pocas veces al día).
- **Olvidar el presupuesto del módulo 68**: avisos duplicados, y la duda de cuál es el bueno.

---

## 🏋️ Ejercicio

1. **Solo lo de Gastos.** Todo lo que crea Terraform lleva la etiqueta `proyecto = gastos` (`default_tags`, módulo 86). Haz que el presupuesto y el resumen cuenten **solo** lo que tiene esa etiqueta. ¿Qué paso a mano hace falta en la consola, y qué no quedaría contado?
2. **Una *budget action* en vez de la Lambda.** Escribe en Terraform el freno con una acción de AWS Budgets (`aws_budgets_budget_action`) que pare la máquina. ¿Qué problema tiene en *Gastos*, y cuándo sería mejor que la Lambda?
3. **El resumen, también por la semana.** Añade al resumen la comparación con la semana anterior ("esta semana: 4,10 $, la anterior: 2,30 $") y su test con `Stubber`. ¿Cuántas peticiones a Cost Explorer añade al mes?

<details>
<summary>Solución</summary>

**1. Solo lo de Gastos.** Las etiquetas no aparecen en la facturación hasta que se **activan como etiquetas de asignación de costes**: *Billing → Cost allocation tags → proyecto → Activate* (tarda hasta 24 horas, y solo cuenta desde ese momento, no hacia atrás). Luego, en el presupuesto:

```hcl
  cost_filter {
    name   = "TagKeyValue"
    values = ["user:proyecto$gastos"] # el formato de Budgets: user:<clave>$<valor>
  }
```

Y en el resumen, el filtro de Cost Explorer combinado con el de los créditos:

```python
FILTRO = {"And": [SIN_CREDITOS, {"Tags": {"Key": "proyecto", "Values": ["gastos"]}}]}
```

Lo que **no** queda contado: lo que no lleva la etiqueta. Aurora (la crea `crear-aurora.sh`, no Terraform: añádele `--tags Key=proyecto,Value=gastos`), el *bucket* del estado de Terraform y los cargos que no son de un recurso (Cost Explorer, los impuestos). Por eso el presupuesto **de la cuenta** debe seguir existiendo: el de la etiqueta dice cuánto cuesta el proyecto; el de la cuenta, cuánto cuesta todo.

**2. Una *budget action*.**

```hcl
resource "aws_budgets_budget_action" "freno" {
  budget_name        = aws_budgets_budget.mensual.name
  action_type        = "RUN_SSM_DOCUMENTS"
  approval_model     = "AUTOMATIC"
  notification_type  = "ACTUAL"
  execution_role_arn = aws_iam_role.budgets_accion.arn # puede ec2:StopInstances y ssm:StartAutomationExecution
  action_threshold {
    action_threshold_type  = "PERCENTAGE"
    action_threshold_value = 100
  }
  definition {
    ssm_action_definition {
      action_sub_type = "STOP_EC2_INSTANCES"
      region          = var.region
      instance_ids    = [aws_instance.gastos[0].id] # ← el problema
    }
  }
  subscriber {
    address           = var.alertas_email
    subscription_type = "EMAIL"
  }
}
```

El problema: **`instance_ids` es una lista fija**, y en *Gastos* la máquina se destruye y se crea con `encendida` (con un ID nuevo cada vez). Con `encendida = false`, `aws_instance.gastos[0]` ni siquiera existe y el `plan` falla. Habría que crear la acción solo cuando la máquina existe (`count = var.encendida ? 1 : 0`) y aceptar que se recrea con cada máquina. Es mejor que la Lambda cuando las máquinas son fijas: no hay código que mantener, tiene modo de **aprobación manual** (`approval_model = "MANUAL"`: Budgets pide confirmación antes de actuar) y queda registrada en el historial del presupuesto. Con máquinas desechables, la Lambda que busca por etiqueta encaja mejor.

**3. La semana.** Una petición más a `get_cost_and_usage` con `Granularity="DAILY"` de los últimos 14 días (sin agrupar), y sumar los 7 últimos y los 7 anteriores. En el test, un `stubber.add_response` más con dos semanas de días y el texto esperado. Añade **una** petición al día: unos 0,30 $ al mes. (Con esa misma petición diaria se podría calcular también el total del mes, sumando sus días, y ahorrar otra.)
</details>

---

## 🎤 Preguntas de entrevista

<details>
<summary>¿Cómo controlas el gasto en una cuenta de AWS?</summary>

Con un presupuesto en AWS Budgets que avisa por previsión y al 50 y 80 % de lo gastado, y un freno automático al 100 % que para (no destruye) lo que más gasta, limitado por etiqueta. Además, Cost Anomaly Detection por servicio, para lo que se dispara aunque el total no llegue, y un resumen diario por email con lo gastado por servicio. Todo en Terraform, con tests. Y lo que más ahorra no es un aviso: es el diseño, con la máquina destruida cuando no se usa y Aurora que se pausa sin conexiones.
</details>

<details>
<summary>Tienes créditos de AWS. ¿Por qué tu presupuesto no avisa?</summary>

Porque por defecto un presupuesto mide el coste neto, después de créditos, y con créditos es 0. Hay que decirle que no los reste (`include_credit = false`) para medir lo que se consume. Y la alarma de facturación de CloudWatch no la usaría para eso: `EstimatedCharges` es la factura estimada, y la documentación no dice cómo cuenta los créditos. Para el gasto bruto: Budgets sin créditos o Cost Explorer filtrando `RECORD_TYPE`.
</details>

<details>
<summary>¿Qué es el problema del <i>confused deputy</i> y dónde te lo encontraste?</summary>

Cuando un servicio con permisos (el "ayudante") actúa en nombre de otro y se le puede engañar para que use sus permisos en recursos ajenos. En AWS pasa con las políticas de recursos que dan permiso a un servicio (`budgets.amazonaws.com` puede publicar en mi tema de SNS): sin más condición, el presupuesto de **otra** cuenta podría publicar en mi tema, porque quien publica es el servicio. Se evita con `aws:SourceAccount` (o `aws:SourceArn`) en la política. Lo puse en los temas en los que publican Budgets y las alarmas de CloudWatch.
</details>

<details>
<summary>¿Por qué EventBridge Scheduler y no una regla de EventBridge para una tarea diaria?</summary>

Porque Scheduler entiende zonas horarias (`schedule_expression_timezone = "Europe/Madrid"`), y una regla clásica solo UTC: el resumen de las 8:00 llegaría a las 9:00 en invierno y a las 10:00 en verano. Además, Scheduler invoca la Lambda con un rol propio, sin tocar la política de recursos de la función, y tiene reintentos y ventana flexible si hicieran falta.
</details>
