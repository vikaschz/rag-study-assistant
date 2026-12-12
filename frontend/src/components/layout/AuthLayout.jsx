import Brand from './Brand.jsx'

export default function AuthLayout({ title, children }) {
  return (
    <main className="grid min-h-screen place-items-center bg-canvas px-4 py-8 sm:py-12">
      <section className="surface w-full max-w-md px-5 py-7 shadow-soft sm:px-8 sm:py-8" aria-labelledby="auth-title">
        <Brand to="/login" />
        <h1 id="auth-title" className="mt-6 text-2xl font-bold tracking-tight text-ink sm:text-3xl">{title}</h1>
        {children}
      </section>
    </main>
  )
}
