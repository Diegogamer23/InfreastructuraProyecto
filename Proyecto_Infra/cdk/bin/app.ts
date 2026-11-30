import * as cdk from 'aws-cdk-lib'
import { FinanzasClarasStack } from '../lib/finanzas-claras-stack'

const app = new cdk.App()

new FinanzasClarasStack(app, 'FinanzasClarasCdk', {
  // Mantener el mismo nombre físico permite que un futuro diff apunte a la pila
  // existente. No ejecutar deploy hasta revisar el diff y confirmar la cuenta.
  stackName: 'Proyectoinfrainicial',
})

app.synth()
