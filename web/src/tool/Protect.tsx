import { useState } from 'react'
import { api, Problem } from './data'

export const post = <T,>(path: string, body: unknown) => api<T>(path, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) })

/** Show a new recovery password, and go on only when it was typed back. */
function NewPassword({ button, done }: { button: string; done: () => void }) {
  const [shown, setShown] = useState('')
  const [typed, setTyped] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const start = async () => {
    setError('')
    try { setShown((await post<{ password: string }>('protection/password', {})).password) } catch (e) { setError((e as Problem).message) }
  }
  const send = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true); setError('')
    try { await post('protection', { password: typed }); done() } catch (x) { setError((x as Problem).message) }
    setBusy(false)
  }
  if (!shown) return <>{error && <p className="problem" role="alert">{error}</p>}<p><button className="button strong" onClick={start}>{button}</button></p></>
  return (
    <form className="password" onSubmit={send}>
      <p><b>1. Save this recovery password outside this Mac,</b> for example on paper or in a password manager on your phone. It is shown only now. Without it, a backup cannot be opened on another Mac. Nobody can reset it.</p>
      <output>{shown}</output>
      <label htmlFor="again"><b>2. Type or paste it back from where you saved it.</b></label>
      <input id="again" type="text" autoComplete="off" spellCheck={false} required value={typed} onChange={(e) => setTyped(e.target.value)} />
      {error && <p className="problem" role="alert">{error}</p>}
      <p><button className="button strong" disabled={busy}>{busy ? 'Encrypting…' : 'I have saved it'}</button></p>
    </form>
  )
}

export function SetUp({ old, done }: { old: boolean; done: () => void }) {
  return (
    <div className="home">
      <h1>Protect your portfolio first</h1>
      <p>Your holdings, their history and your price key are encrypted on this Mac. The key is kept in the macOS Keychain, so you will not be asked for a password in daily use.</p>
      <p>You also get one recovery password. You need it if this Mac is wiped or replaced.</p>
      {old && <p className="success">Your holdings from the earlier version are here. They are encrypted in this step, and the readable file is removed only after the encrypted one was tested.</p>}
      <NewPassword button="Create my recovery password" done={done} />
      <OpenBackup done={done} />
    </div>
  )
}

export function Unlock({ done }: { done: () => void }) {
  const [typed, setTyped] = useState('')
  const [error, setError] = useState('')
  const send = async (e: React.FormEvent) => {
    e.preventDefault(); setError('')
    try { await post('protection/unlock', { password: typed }); done() } catch (x) { setError((x as Problem).message) }
  }
  return (
    <div className="home">
      <h1>Enter your recovery password</h1>
      <p>Your portfolio is here and encrypted, but this Mac’s Keychain does not hold its key. The recovery password opens it once and puts the key back.</p>
      <form className="password" onSubmit={send}>
        <label htmlFor="recovery">Recovery password</label>
        <input id="recovery" type="text" autoComplete="off" spellCheck={false} required placeholder="XXXXX-XXXXX-XXXXX-XXXXX-XXXXX" value={typed} onChange={(e) => setTyped(e.target.value)} />
        {error && <p className="problem" role="alert">{error}</p>}
        <p><button className="button strong">Open my portfolio</button></p>
      </form>
      <OpenBackup done={done} />
    </div>
  )
}

function OpenBackup({ done }: { done: () => void }) {
  const [file, setFile] = useState<File | null>(null)
  const [typed, setTyped] = useState('')
  const [error, setError] = useState('')
  const send = async (e: React.FormEvent) => {
    e.preventDefault(); setError('')
    if (!file) return
    try {
      const got = await api<{ holdings: number; days: number; old: string }>('backup', { method: 'POST', body: file, headers: { 'x-password': typed.replace(/[^\w -]/g, ''), 'content-type': 'application/octet-stream' } })
      alert(`Backup opened: ${got.holdings} holdings, ${got.days} recorded days.${got.old ? ` What was here before is in the folder “${got.old}” in ~/.filing-comps.` : ''}`)
      done()
    } catch (x) { setError((x as Problem).message) }
  }
  return (
    <details>
      <summary>Open a backup from another Mac</summary>
      <form className="password" onSubmit={send}>
        <label htmlFor="zip">Backup file (.zip)</label>
        <input id="zip" type="file" accept=".zip" required onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        <label htmlFor="zip-password">Recovery password of that backup</label>
        <input id="zip-password" type="text" autoComplete="off" spellCheck={false} required value={typed} onChange={(e) => setTyped(e.target.value)} />
        <p>What is on this Mac now is not deleted. It moves to a folder beside the new data.</p>
        {error && <p className="problem" role="alert">{error}</p>}
        <p><button className="button">Open this backup</button></p>
      </form>
    </details>
  )
}

/** At the foot of the portfolio: what is protected, what is not, and the backup. */
export function Protection({ done }: { done: () => void }) {
  const [again, setAgain] = useState(false)
  return (
    <section className="block protection">
      <h2>Protection and backup</h2>
      <div className="two">
        <div>
          <p><b>Protected:</b> your holdings, their history, the saved prices and your price key are encrypted on disk. A copy of the files, a lost backup or a stolen disk shows nothing without the key.</p>
          <p><b>Not protected:</b> anyone who uses this Mac while you are logged in, and any program that runs under your account, including one installed by whoever manages this Mac. The companies you looked up and your SEC contact address are not encrypted. Excel files you upload stay as they are.</p>
        </div>
        <div>
          <p>Save a backup outside this Mac after each change. It opens only with your recovery password.</p>
          <p className="buttons"><a className="button strong" href="/api/backup">Save an encrypted backup</a>
            <button className="button" onClick={() => setAgain(!again)}>{again ? 'Keep the old recovery password' : 'Make a new recovery password'}</button></p>
          {again && <><p>Backups you saved before still need the old password.</p><NewPassword button="Show a new password" done={() => { setAgain(false); alert('The new recovery password is active. Save a new backup now.') }} /></>}
          <OpenBackup done={done} />
        </div>
      </div>
    </section>
  )
}
