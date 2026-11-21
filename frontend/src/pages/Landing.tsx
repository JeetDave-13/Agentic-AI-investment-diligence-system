import { Capabilities } from '../components/landing/Capabilities'
import { FinalCta } from '../components/landing/FinalCta'
import { Hero } from '../components/landing/Hero'
import { HowItWorks } from '../components/landing/HowItWorks'
import { ProductPreview } from '../components/landing/ProductPreview'

export default function Landing() {
  return (
    <>
      <Hero />
      <HowItWorks />
      <Capabilities />
      <ProductPreview />
      <FinalCta />
    </>
  )
}
